# Jump Master: how it fits together and how to add a feature

For engineers adding features. The user guide is [README.md](README.md); release gates are in [PLAN.md](../PLAN.md).

## Processes

```
JumpMaster.exe (WPF, pc/*.cs)            one per user session
  │ stdin: request line, then control lines {"op": ...}
  │ stdout: event lines {"kind": ..., "text": ...}       (stderr: diagnostics, never shown)
  ▼
runtime\python.exe -I -B bridge.py       one per task (pc/bridge.py + pc/freefall_pc)
  │ hosts the brain (src/freefall, Hub) on ws://127.0.0.1:<random>/v1/session
  │ starts the native client with a one-time token proof
  ▼
freefall-windows.exe                     one per task (clients/windows, clients/core)
     screen capture, UI Automation, input; Esc twice stops it
```

- The UI starts a new worker for every task and writes one JSON request line. In Local commands or with a Live key saved it starts the next one ahead (`bridge.py --warm`, features/WarmWorker.cs): that worker loads the features and the brain's Live modules and waits for its request. It holds no key, no microphone and no screen until then, and exits without a word when the UI closes its stdin. The worker validates it (`freefall_pc/request.py`), builds the brain `Config`, starts the brain and the client, and prints event lines until the task ends.
- Only the worker gets the selected provider's key. It removes every `FREEFALL_*` variable and every provider key from its environment first. The client gets the task and the owner proofs, never a key.
- End of stdin means the UI is gone: the worker ends its client and exits at once. On Windows the worker also sits in a job object that kills the client with it.
- The worker sees every message between brain and client (`freefall_pc/activity.py`). Feature hooks run there.

## The control protocol

The Desks notes dialog uses a separate text-only worker. After an explicit click,
`bridge.py --notes` reads one JSON object with a `notes` string from stdin.
The existing ChatGPT provider must report a ChatGPT account before it receives
any notes. No desktop session or command executor starts. A single table passes
the same checks as a Live draft and returns as `result` for review. Closing the
dialog stops the worker. Saving uses the existing local editor.

UI to worker, on stdin: the first line is the request, every later line is one JSON object `{"op": "<name>", ...}`. The worker ignores (and logs to stderr) unknown ops, malformed lines and handlers that fail.

Worker to UI, on stdout: one JSON object per line with `kind` and `text` and any other fields. The UI ignores kinds nobody registered.

Add a row when you add an op or a kind.

| Direction | Name | Fields | Meaning | Owner |
|---|---|---|---|---|
| UI to worker | `stop` | | Stop gracefully: the brain stops the task, the client ends, then `stopped`. The UI kills the worker if it has not exited 1.5 s later | core |
| worker to UI | `step` | `text` | A planned or performed command line | core |
| worker to UI | `playbook_match` | `text`, `role` | Unique named Local command matching the requested `playbook_role`. Only keep a taught step after a separate press acknowledgement. | playbooks |
| worker to UI | `control_list` | `items` (up to five name and role pairs), `total` | Local command search results for the current task. Display only, never executable command text. | ControlList |
| worker to UI | `screenshot` | `id`, `jpeg` or error text | Single-use response to the `screenshot` token in a Background or Drive request, containing the accepted image as base64. The UI owns the destination. | screenshot |
| worker to UI | `summary` | `text` | The task's last note when it is done | core |
| worker to UI | `reply` | `text` | What the assistant said | core |
| worker to UI | `point` | `text`, `x`, `y` | A pointer in physical screen pixels: display 1, or any display for a frame with a `region` (a shared app, a chosen display; issue 23) | core |
| worker to UI | `error` | `text` | Something failed; shown as an Issue | core |
| worker to UI | `stopped` | `text` | The task was stopped (Stop, Esc twice) | core |
| worker to UI | `done` | `text` | The task finished | core |
| UI to worker | `review` | `id`, `approve` | The answer to one open review challenge. Unknown, repeated and late answers are ignored | review (issue 1) |
| worker to UI | `review` | `text`, `id`, `region` | Ask to allow one sensitive step once: the step, up to five visible fields as "Name: value" and what is missing, the app's screen region | review (issue 1) |
| worker to UI | `dismiss` | `id` | Close that review window (answered or expired) | review (issue 1) |
| worker to UI | `paused` | | The user took over the selected app; the client ended. The UI offers Resume | pause (issue 2) |
| worker to UI | `completed` | `text` | A step the client acknowledged; Resume passes these to the next task | pause (issue 2) |
| worker to UI | `toolbar_check` | `id`, `points` | Physical pixels to clear before an acting batch with `avoid_toolbar` | companion |
| UI to worker | `toolbar_ready` | `id`, `clear` | Matches one batch. After a refusal or a 1.5 s timeout the batch is still sent. | companion |
| worker to UI | `setup_ping` | `text`, `ok` | The answer of Test model connection (request field `setup_ping`); the worker then stops before the client starts | setup_check |
| worker to UI | `task_report` | `report`, `detailed`, `steps`, `screen_ms`, `model_ms`, `app_ms` | Once per finished or failed task, before `done`: the report text in two renderings and timing medians (null when not measured) | task_report |
| worker to UI | `review` (added) | `seconds` | How long it waits for the answer: 600 with a shared app or a desk whose table is whole, which the client compares again before the step, else 45 (whole screen, Live, no controls or more than the table holds). Less when the usage limit in minutes ends sooner. The task's time limit stands still meanwhile | review (issue 1) |
| worker to UI | `review` (added) | `destination` | Where the step goes ("To · sam@example.com"), or null; `region` is null when the app is minimized, off screen or on another display (the UI then shows the review by its own window) | review (issue 1) |
| worker to UI | `review` (added) | `mismatch` | true when the task's own model says that the screen does not match the request; false when it says anything else, fails, takes over 2.5 s or is not asked. Never its words: the UI shows a line of its own over the question. It informs only | match_check.py, review (issue 1); `DeskRules.Mismatch` |
| worker to UI | `question` | `text`, `id`, `task`, `seconds` | Jump Master asked a clarifying question; the task stays open. `id` is a single-use token | question (issue 8) |
| UI to worker | `answer` | `id`, `text` | The answer (1 to 500 characters) to the open question: text for the same task, never an approval. Unknown, repeated and late answers are ignored | question (issue 8) |
| worker to UI | `question_end` | `id`, `text`, `answered` | The question closed: answered, or `text` says why (no answer in time) | question (issue 8) |
| UI to worker | `correct` | `id` (1 to 64 characters), `text` | Change the running task: steps not yet run are held at once, the old plan's late replies and results are dropped by command id, and the brain continues with the goal, every change and what ran. Text only: never an approval, another app, mode or sharing | correction (issue 7) |
| worker to UI | `correction` | `text`, `id`, `state` held/applied/refused; at applied `done`, `uncertain`, `not_started` (step lines) | The change was taken and steps are held; it reached the new plan with what ran, what may have run and what was dropped; or it was refused (`text` says why) | correction (issue 7) |
| worker to UI | `time_left` | `seconds`, `state`, `can_continue`, `limit`, `text`, `steps` | The task's time: `state` running, warning (30 s left), holding (steps wait `seconds` for more time) or ended (`text` and `steps`: what ran) | time_limit (issue 28) |
| UI to worker | `time_continue` | | Add the task's allowance again, never past 30 minutes from the start | time_limit (issue 28) |
| worker to UI | `mark_frame` | `seq`, `width`, `height`, `region`, `display` | A frame the client captured, in physical pixels; marks name it by `seq` | marks |
| worker to UI | `mark` | `text` (label), `op` add/erase/clear, `shape` circle/box/step, `x`, `y`, `w`, `h`, `n`, `id`, `keep`, `seq` | A Guide mark in frame pixels | marks |
| UI to worker | `marks` | `event` cleared/dismissed, `ids` | The person removed marks; told to the brain as a `draw.event` | marks |
| worker to UI | `frames_held` | `text` | The client holds frames (a password field it cannot place, the shared app split across displays): a plain sentence; `text` empty once frames flow again | frame_mask (issue 17) |
| worker to UI | `sent_picture` | `id`, `jpeg` | A picture that a model request is about to carry, as the service gets it; each once per task | sent |
| worker to UI | `sent` | `n`, `pictures` (ids), `words` (`[{role, text}]`, only what no earlier request carried), `others` | One model request, just before it goes. Held in the app's memory only, never logged. `others`: a second model or a pointer server is chosen, and what goes there is not shown | sent |
| worker to UI | `screen_table` | `columns`, `rows` (lists of text), `check` (`[row, column]` of each value that is not in the window's words), `aimed`, `problem` (why there is no table); with `check_file` also `pages`, `more`, `left` (finds over the limit) | The model answered the one question of a table task. Shown as text only | screen_table |
| worker to UI | `screen_dates` | `items` (`what`, `place`, `start`, `end`, `zone`, `end_zone`, `check`: what does not fit, in words), `left` (how many could not be read), `aimed`, `problem` | The dates a window shows. Shown as text only | screen_table |
| worker to UI | `usage` | `call` (unique per request), `phase` start/end, `images`; at end `input_tokens`, `output_tokens` (null when the service did not report them), `complete`; `checks_uncounted` | One model request of the task, counts only. The UI counts each `call` once | usage (issue 15) |
| worker to UI | `key_limit` | `text`, `limit` minute/day/credit/unknown, `seconds` | A desk's model service refused for a limit of the key. `seconds`: the desk waits and goes on by itself then (at the next `usage`). `seconds` null: the limit is used up for today or there is no credit, and the desk ends (`error` follows) | desk |
| worker to UI | `usage_limit` | `text`, `limit` requests/time | The usage limit was reached: the next model request was refused, queued steps are dropped, the task stops (`stopped` follows) | usage (issue 15) |
| worker to UI | `video_start` | `start` | A video search read the player: where the video was before it moved it | video_search (issue 16) |
| worker to UI | `video_moment` | `text`, `found`, `at` (seconds or null), `start`, `reason` | The search result: the video is paused at `at`, or back at `start` | video_search (issue 16) |
| worker to UI | `mail_answers` | `rows` (`[{who, text}]`), `read` (messages), `partial`, `dropped`, `unclear`, `aimed` | The mail list on the screen was read and the model named the messages that ask for an answer. `text` is the message as it was read and masked; `dropped`: numbers that are not in the list; `unclear`: the reply could not be read; `aimed`: a message seems to give orders to a model | mail_answers |
| UI to gateway | first line, `answer`, `close` | `{app, mode, endpoint}`; `id`, `outcome`, `reply`, `summary`, `problem` | Local MCP gateway (`bridge.py --mcp-host`, not a worker): the connection the person approved; the result of one MCP task; disconnect | mcp (issue 27) |
| gateway to UI | `mcp_ready`, `mcp_task`, `mcp_stop`, `mcp_closed` | `port`; `id`, `text`; `id`; `text` | Listening on 127.0.0.1; an MCP client asks for a task (the UI runs it as a typed task, with approval); it asks to stop it; the gateway closed itself | mcp (issue 27) |
| worker to UI | `routine_offer` | `text` (the task), `plan`, `steps` (readable lines), `app` | After a finished Background task in one app: steps by control role and label the UI may offer to save. Sent after `done` | routines (issue 41) |
| worker to UI | `guide_target` | `text` (name), `role`, `automation_id`, `state` (on/off/mixed or null), `rect`, `frame`, `region` | In a Guide task in one app: the element-table entry a `point #N` came from, as data. The UI keeps the newest as the suggestion | guide_act (issue 9) |
| worker to UI | `guide_act` | `text`, `outcome` done/already/missing/moved/unknown/unconfirmed/stopped, `verified` | The result of one step from a Guide pointer (request field `guide_act`); `verified` only when a fresh table shows the wanted state | guide_act (issue 9) |
| worker to UI | `live_draft` | `text` (TSV, up to 4000 characters) | The owner session can propose one editable update. The newest valid table stays in memory until review after Live exits. No file operations or automatic submission. | live, LiveDraft |
| worker to UI | `live_timing` | `stage`, `ms` (from the request); at worker_ready `startup_ms`, `warm`; at first_audio `early_ms` | How far a Live start has come: worker_ready (the worker takes `audio` from now; the app holds what it heard until this line), client_connected, first_frame, live_on, first_audio. Audio heard before the session is up is kept (the newest 15 s) and sent in order once Live is on and the first frame is there | live |
| worker to UI | `handoff_offer` | `text` (the task), `items` (`[{label, value}]`), `hint`, `app` | After a finished task in one app: items the model proposed to carry to another app (its words, data only). Sent after `done` | handoff (issue 11) |

Request fields today: `vendor model key task context instructions desktop mode app identity approved`. Features add `decider decider_key model_speed pointer_url` (decisions.py), `base_url key_for` (endpoints.py), `setup_ping`, `screen_table` (screen_table.py: true, Guide and one app only), `check_file` (screen_table.py: the path of a PDF, a .docx or a picture, with `screen_table` only), `screen_dates` (screen_table.py: today's date, with `screen_table` only), `app_notes`, `marks`, `time_limit` (seconds: 120, 300, 600, 900 or 1800; time_limit.py), `exclude_apps` and `exclude_sites` (frame_mask.py), `pace` (pace.py), `open_allowed` (review_open.py), `usage_budget` (usage.py: what is left of the usage limit, `{"requests": n|null, "seconds": s|null}`) `routine` (routines.py: `{name, plan}`), `live_routines` (routines.py, only with `live`: a list of `{name, plan}`; the names may reach the Live service, the plans never do), `guide_act` (guide_act.py: `{role, name, automation_id, want, state, rect, frame, region}`, Background only, task text `act_text`), `handoff` (handoff.py: `{from, items}`, the task ends with exactly `carried(from, items)`, `context` empty), `desk` (desk.py: `{"endpoint"}`, the address of a desk's browser on 127.0.0.1; Background with no app, never with Live, a display, local commands or the demo), `video_search` (video_search.py: `{"what", "from", "to"}` or `{"seek"}`, Background only), `mail_answers` (mail_answers.py: `true`, Dry run or Guide in one app, with an allow list of other fields) and `display` (displays.py, checked by `request.check_display`: `{"number": n, "bounds": [x, y, w, h]}`, one whole display instead of the primary screen; never with `app`). Any other field is refused unless a Python feature declares it with `hooks.request_field`.

## Where the 0.4.0 features live

| Issue | UI (pc/) | Worker (pc/freefall_pc/) | Native client (clients/) |
|---|---|---|---|
| 1 single-use review | `Session.cs` (`ReviewAction`, `Decide`) | `features/review.py` | `core/src/session.rs` `Client::recheck` (`reviewed_seq`); `protocol` `WireCommand.reviewed_seq` |
| 2 pause on takeover | `Session.cs` (`PauseOrResume`, `PauseState`), `App.cs` `Run(resume)`, `Native.cs` Esc twice while paused | `features/pause.py` | `session.rs` `scoped_takeover`, `windows/src/win/monitor.rs` `Monitor::scoped` |
| 3 hands-free | `HandsFree.cs`; rules in `features/HandsFreeRules.cs` (`Spoken.Decide`), self-test `features/HandsFreeChecks.cs` | (a normal task per request) | |
| 4 directed speech, playback guard | `features/HandsFreeRules.cs` (`Spoken.Classify`, `Clean`, `IsStop`), `HandsFree.cs` (`Hear`, `HearPartial`, `CheckPlayback`), `Playback.cs` | | |
| 5 early preparation | `Preparation.cs`, `features/HandsFreeRules.cs` (`Spoken.PreviewName`, `Partials`) | | |
| 6 adaptive refresh, stale recheck | `App.cs` (`stale_target` message) | `activity.py` (`stale`: no summary) | `runner.rs` `wait_for_task`, `session.rs` `refresh_interval`, `before_post`, `recheck` |
| 17 password fields, hidden apps | `features/HiddenApps.cs` (`exclude_apps`, `exclude_sites`, review line, `frames_held` row) | `features/frame_mask.py`, `worker.py` (`--private pid:N`), `hooks.client_options` | `windows/src/mask.rs`, `windows/src/sites.rs`, `win/ax.rs` `secure_fields` and `private_site`, `win/capture.rs`; `core/src/session.rs` `frame_plan`, `hold_frames`; `protocol` `ClientState.frames_held` |
| 31 follow the app across displays | | | `core/src/geometry.rs` `placement`; `session.rs` `follow_app`, `geometry_from` |
| 23 displays: app titles, companion docking | `features/Displays.cs`, `features/DisplayLayout.cs` (pure, tested on Linux), `Companion.cs` `PositionBar` | | |
| 23 share one display; overlays on any display | `features/DisplayShare.cs` (list entries, `ScreenAt`, `ShareWords`, `MonitorsNow`, `PointerAt`), `features/MonitorMap.cs` (pure: physical pixels to DIPs per display, tested on Linux); used by `Native.cs` `Mark`, `features/Marks.cs`, `features/Cards.cs` | `features/displays.py` (request field `display`, flags `--display`, `--display-bounds`), `request.check_display`, `activity.py` (`point` on any display) | `core/src/runner.rs` `chosen_display`; `session.rs` `display_chosen` (frames carry `region`, an unplugged display ends the run); `windows/src/win/capture.rs` pinned display ids |
| 14 action pace | `features/ActionPace.cs` (Profile `ActionPace`) | `features/pace.py` (request field `pace`, flag `--pace-slow`) | `core/src/pace.rs`, `session.rs` `post_paced` |
| 18 open apps, folders, links | `features/OpenApproval.cs` (request field `open_allowed`) | `features/review_open.py` (flag `--open`, binds `open_approved`) | `core/src/open.rs`, `session.rs` `open`, `windows/src/open.rs`, `win/open.rs`; `protocol` `WireCommand.open_approved` |
| 8 clarifying questions | `features/Question.cs` (hands-free answers through `HandsFree.cs` `liveAnswer`) | `features/question.py` | |
| read aloud | `Native.cs` (`ReadAloud`, `Silence`), `features/Aloud.cs` (a waiting step, a failed task, `Check_Aloud`); the words in `features/AloudRules.cs` (tested on Linux through `pc/check/websearch/`) | | |
| 28 time limit per task | `features/TimeLimit.cs` | `features/time_limit.py`; `context.py` `client_seconds`, `worker_seconds` used by `worker.py` | |
| 7 change a running task | `features/Correction.cs` (`CorrectTask`, from `Companion.cs` `SubmitBar`; hands-free through `liveAnswer`), rules in `features/TaskChangeRules.cs` | `features/correction.py` | brain `Session.expect_recheck`, `dispatch.py` `WireGate` (`RECHECK_REASON`: a step that may already have run is reviewed before it repeats) |
| 2 resume after the app closed or was replaced | `features/ResumeTarget.cs` (run check, approval line), rules in `features/TaskChangeRules.cs` | | |
| 1 review fallback and destination | `features/ReviewFallback.cs` (`PlaceReview`, `ReviewDestination`) | `features/review.py` (`destination`, `_region`, `decline_all`) | |
| 41 routines | `features/Routines.cs`; when a task in the person's words is a saved one in `features/RoutineRules.cs` (pure: exact, near or none; tested on Linux through `pc/check/followup/`). Every match asks first (run it, do it as a task, cancel); a yes sends the task `run <name>` with the new words in `plan.request`; the brain fills each typed step from there and checks it again. Blanks need a typed step, one word each, in an empty search field whose name says search. Enter after it is not recorded: in Background the client reports no focus for an app that is not in front | `features/routines.py` (request field `routine`, `routine_offer`, `routine_handoff` off: a missing control stops the task). In Live: request field `live_routines`, host tool `run_routine`, the card through `review.ask` | brain `tasks/routines.py`, `server/routines.py`; in Live `LiveAgent.run_routine` |
| 9 Guide pointer to one step | `features/GuideAct.cs`; rules in `features/GuideActRules.cs` (tested on Linux through `pc/check/followup/`) | `features/guide_act.py` (planner, no model request, one-press wire guard) | `windows/src/uia.rs` `reads_state`, `toggle_value`; `win/ax.rs` reads checkbox and option state into `value` |
| a walkthrough, one step at a time | `features/Walk.cs` (`TryWalk`, the card, the click that ends a step, the mode that stays Guide until the end, `Check_Walk`); the sentences and the words for the model in `features/WalkRules.cs` (tested on Linux through `pc/check/websearch/`); marks by `features/Marks.cs` | none: each step is a Guide task | |
| the Up key brings back what was asked | `features/Recall.cs` (`Remember`, called where a person sends the box, never from `Run`; `RecallKey` on the task box and the companion's field; `Check_Recall`); in memory only | none | |
| what you can ask: the home screen's two examples and the list | `features/ExampleList.cs` (`ExamplePair`, `OpenExamples`, `Check_ExampleList`); the sentences, where each belongs and the words that open the list in `features/ExampleRules.cs` (tested on Linux through `pc/check/websearch/`). A new sentence to type gets a line there |
| adding a service key | `features/FirstKey.cs`, `Settings.cs`; rules in `features/KeyRules.cs` and the write of settings.dat in `features/SettingsFile.cs` (both tested on Linux through `pc/check/keys/`) | `features/setup_check.py` | |
| 11 carry items to another app | `features/Handoff.cs`; rules in `features/HandoffRules.cs` | `features/handoff.py` (`carry` notes, `handoff_offer`, request field `handoff`) | |
| desks: tasks in browsers of their own | `features/Desks.cs` (the window, one worker per desk, take over and hand back, results table, `Check_Desks`), `features/DeskSheet.cs` (`DeskSheet`: the facts each desk reports, answers read by name into one table, the planning desk's plan; `DeskFiles`: that table as an .xlsx workbook and a .pptx presentation), `features/DeskBrowser.cs` (`DeskRules`, `DeskBrowser`: headless Edge with a new profile in a job object, `DeskLink`: the app's own DevTools connection for pictures and takeover input; checked on any OS by `pc/check/desk/`). See [DESKS.md](DESKS.md) | `features/desk.py` (request field `desk`, flag `--desk`, planner note); `review.py`, `review_open.py`, `task_report.py` know a desk is bound | `windows/src/desk.rs` (`backends`: capture, element table, input and probe over the DevTools protocol), `lib.rs` `run_desk`; `core/src/runner.rs` `--desk` |
| Due this week | `features/Due.cs` (the window, `Check_Due`), `features/DueHome.cs` (the home line and `TryDueCommand`, `Check_DueHome`), `features/DueCommand.cs` (the words that open it), `features/CalendarFeed.cs` (iCal to the days ahead), `features/FeedZone.cs` (the time zones a feed describes), `features/DueLink.cs` and `features/DueLinkRules.cs` (the link: a secret in settings.dat, never in a request). The pure ones are tested on Linux through `pc/check/due/` | `calendar_link.py`, a process of its own for one https GET; the link arrives on its input | |
| What needs an answer | `features/MailAnswers.cs` (`TryMailAnswers`, the window, `Check_MailAnswers`), `features/MailRules.cs` (the words that ask for it and what is said about gaps; tested on Linux through `pc/check/websearch/`) | `mail_answers.py`: one model request with the text of the list, no tools and no picture; the only line of the task is `done` | the element table, as for any task |
| a table from the screen | `features/ScreenTable.cs` (`TryScreenTable`, called from `App.cs` `Run`; the window, `Check_ScreenTable`); the sentences in `features/TableRules.cs` (pure, tested on Linux through `pc/check/websearch/`); the workbook in `features/DeskSheet.cs` (`SaveTable`) | `freefall_pc/features/screen_table.py`: `Calls.planner` asks the one question and yields only `done` | `screen_table` |
| check the screen against a file | `features/CheckFile.cs` (`TryCheckFile`, the choice of the file, `Check_CheckFile`) in the window of `features/ScreenTable.cs`; the sentences in `features/CheckRules.cs` (tested on Linux through `pc/check/websearch/`) | `features/screen_table.py` (`check_file`), pages through `features/view_files.py` `picture`, Word files through `word_text.py` | `windows/src/win/picture.rs`: `--picture PATH PAGE` |
| dates on the screen for the calendar | `features/Dates.cs` (`TryDates`, the window, time zones through `icu.dll`, `Check_Dates`); the sentences, the Google form and the calendar file in `features/DateRules.cs` (tested on Linux through `pc/check/websearch/`) | `freefall_pc/dates.py`, asked by `features/screen_table.py` (`screen_dates`) | |
| a file dropped on the window | `features/FileDrop.cs` (`DropShow`, `DropGive`; `Check_FileDrop`), the offers in `features/DropRules.cs`; each is a sentence that `Run` takes, and `givenFile` stands for the file picker of `ChosenFile` | none of its own | none |
| the table of a file for Excel | `features/FileTable.cs` (`TryFileTable`, called from `TryScreenTable`; `Check_FileTable`), the sentences and notes in `features/FileTableRules.cs`; the grid, the copy and the workbook are those of `features/ScreenTable.cs` | `features/view_table.py` (request field and event `file_table`): one line of JSON a row, the adding up, and the check against the total in the file | `windows/src/win/picture.rs`, as above |
| dates in a file for the calendar | `features/FileDates.cs` (`TryFileDates`, called from `TryDates`; `Check_FileDates`); the window is that of `features/Dates.cs`, the sentences are in `features/DateRules.cs` | `features/view_dates.py` (request field and event `file_dates`), with the rules of `freefall_pc/dates.py`; reads the file and asks once through `freefall_pc/own_file.py`, as slides do | `windows/src/win/picture.rs`, as above |
| find a file | `features/FindFile.cs` (`TryFindFile`, called from `App.cs` `Run`; the window, the question to the Windows Search index on this PC through OLE DB, `Check_FindFile`); the sentences, the days, the names and the order in `features/FindRules.cs` (`System.IO` only, tested on Linux through `pc/check/websearch/`) | none: no worker and no model | |
| sort files into folders | `features/Tidy.cs` (`TryTidy`, called from `App.cs` `Run`; the window, `Check_Tidy`); the sentences, the plan, the move and the undo in `features/TidyRules.cs` (`System.IO` only, tested on Linux through `pc/check/websearch/`) | none: no worker and no model | |
| undo sorted or renamed files after their window is closed | `features/FilesUndo.cs` (the line on the home screen, `TryFilesBack`, called from `App.cs` `Run`, `Check_FilesUndo`); the words and the undo in `features/TidyRules.cs` | none | |
| name files by what is in them | `features/FileNames.cs` (`TryFileNames`, called from `App.cs` `Run`; the window, `Check_FileNames`; the worker of its own in `features/OwnWorker.cs`); the sentences, the files and the names in `features/NameRules.cs` (tested on Linux through `pc/check/websearch/`); the rename and the undo in `features/TidyRules.cs` | `features/view_files.py` (request field `view_files`; events `view_file`, `view_files_end`): stops before the client starts, so no screen is shared | `windows/src/win/picture.rs`: `freefall-windows.exe --picture PATH [PAGE]`, one PDF page or picture as a JPEG on stdout, in a process that does nothing else |
| receipts to a spreadsheet | `features/Receipts.cs` (`TryReceipts`, the last step, `Check_Receipts`) in the window of `features/FileNames.cs` (`nameBills`); the sentences, the rows and the sums in `features/ReceiptRules.cs` (tested on Linux through `pc/check/websearch/`); the workbook in `features/DeskSheet.cs` `SaveTable` (`pc/check/desk/`) | `features/view_files.py` (request field `view_for`) | |
| slides from a file or about a subject | `features/Slides.cs` (`TrySlides`, called from `App.cs` `Run`; the window, `Check_Slides`); the sentences and the notes in `features/SlideRules.cs` (tested on Linux through `pc/check/websearch/`); the presentation in `features/SlideFile.cs` `SaveOutline`, a Word document in `features/PaperFile.cs` `SavePaper` (both `pc/check/desk/`) | `features/view_slides.py` (request field `slides`; event `slides_ready`): one model request, stops before the client starts, so no screen is shared | `windows/src/win/picture.rs`, as above |
| a web search from one sentence | `features/WebSearch.cs` (the line under the task box, the approval, the plan and the start of its desks; called from `App.cs` `Run` and `Desks.cs` `DeskEnd`); the sentences and the words in `features/WebSearchRules.cs` (pure, tested on Linux through `pc/check/websearch/`) | (desks as above) | |

## Adding a feature

One feature is one Python file and one C# file, both new:

- `pc/freefall_pc/features/<name>.py`: imported at worker startup in sorted name order.
- `pc/features/<Name>.cs`: a `partial class Desktop` part (plus your own classes). `Init_<Name>()` runs at startup; `Check_<Name>()` runs in the `--check` self-test.
- `pc/tests/test_<name>.py`: its tests.

### The task's model requests: `freefall_pc.model_calls`

`model_calls.install(ctx)` (from `on_start`) wraps the model the brain builds for this task (it replaces `freefall.server.session.get_provider` in the worker process; a worker runs one task). It returns the task's `Calls`: `guards` (`fn(calls)` returns a reason to refuse the next request before it is sent; a guard that raises refuses), `observers` (`fn(record)`: counts only, at the start and end of each request) and `planner` (an async generator that writes the task's lines instead of the model; its lines still go through the parser, the gate and the client, and it asks the model through `Metered.request`, so guards and counts apply). Used by usage.py (#15) and video_search.py (#16). A separate decision model (decisions.py) is not wrapped.

### Python: `freefall_pc.hooks`

| Register | Signature | Use |
|---|---|---|
| `request_field(name, validate=None)` | `validate(value, req)` raises `ValueError` | Accept a request field. Runs after the core checks |
| `@on_config` | `fn(cfg, req)`, may return a new `Config` | Adjust the brain `Config`. Provider, dry run, confirmations, Drive, logs, notes, keys and the allowed lists cannot be weakened (`request.GUARDED`) |
| `@on_op("name")` | `fn(ctx, msg)`, sync or async | Handle a control line. `stop` is reserved |
| `@on_client_message(types)` | `fn(ctx, event)` | Client to brain. `types`: a type, a list, or nothing for all |
| `@on_brain_message(types)` | `fn(ctx, event)` | Brain to client |
| `@memory_lines` | `fn(ctx)` returns `str`, a list or `None` | Extra lines for the brain's memory text (not for Local commands) |
| `@on_start` | `fn(ctx)` | The request is accepted, before the client starts |
| `@on_client_started` | `fn(ctx)`, sync and short | Right after the client process started, while it connects: work here overlaps the client's own start (live.py loads the Live modules) |
| `@on_end` | `fn(ctx, outcome)` | `"done"`, `"stopped"` or `"error"` |
| `@client_args` | `fn(ctx)` returns a list of flags or `None` | Extra client flags, only those in `hooks.CLIENT_FLAGS` (`--marks`, `--pace-slow`, `--open`, `--routines`); any other flag refuses the task |
| `@on_core_config` | `fn(cfg, req)`, may return a new `Config` | Runs before `@on_config` and may set guarded fields. Only for a feature that owns one (decisions.py: `decider`; endpoints.py: base URLs). Fail closed with `ValueError` |
| `@settings_query("name")` | `fn(args)` returns a dict, raises `ValueError` | Answer `bridge.py --query name args...` with one JSON line (`{"ok": true, ...}`). No task, no client; the environment is scrubbed first |
| `@client_options` | `fn(ctx)` returns a list of flag, value strings | Flags for the native client. Only flags in `hooks.OPTION_FLAGS` (`--exclude-app`, `--display`, `--display-bounds`, `--desk`); anything else stops the task |

A message hook returns `None` to pass the event on, `hooks.DROP` (or `[]`) to drop it, a dict to replace it, or a list of dicts to replace it with several (inject before or after). To hold a message, drop it, keep it in `ctx.state`, and send it later. Binary frames and the first `session.create` are never hooked. A hook that raises is logged and the message goes on unchanged, so a safety hook must not raise: catch and return `DROP`.

The context (`freefall_pc.context.TaskContext`): `ctx.request`, `ctx.config`, `ctx.state` (a dict; use your feature name as the key; `ctx.state["brain_keys"]` set in `on_start` adds provider key variables for the brain only, never the native client), `ctx.task_id`, `ctx.stopping`, `ctx.emit(kind, text, **fields)`, `ctx.send_to_brain(type, data)`, `ctx.send_to_client(type, data)` (returns an awaitable) and `ctx.stop()`.

Worked example, `pc/freefall_pc/features/step_limit.py`:

```python
"""Step limit: stop a task after N planned steps, and tell the UI how many ran."""
from freefall_pc import hooks


def check_limit(value, req):
    if type(value) is not int or not 1 <= value <= 200:
        raise ValueError("Choose a step limit from 1 to 200.")


hooks.request_field("step_limit", validate=check_limit)


@hooks.on_start
def start(ctx):
    ctx.state["step_limit"] = {"limit": ctx.request.get("step_limit"), "steps": 0}


@hooks.on_brain_message("computer.commands")
def count(ctx, event):
    s = ctx.state["step_limit"]
    s["steps"] += len(event["data"]["cmds"])
    ctx.emit("progress", f"{s['steps']} step" + ("" if s["steps"] == 1 else "s"), steps=s["steps"])
    if s["limit"] and s["steps"] > s["limit"]:
        ctx.stop()          # graceful: the brain stops the task, the UI gets `stopped`
        return hooks.DROP   # and this batch never reaches the client


@hooks.on_op("step_limit")
def change(ctx, msg):
    check_limit(msg.get("value"), ctx.request)
    ctx.state["step_limit"]["limit"] = msg["value"]
```

### C#: extension points on `Desktop`

All in `pc/Extensions.cs` unless noted. Call the `Add*` methods from your `Init_<Name>()`.

| Point | Signature | Use |
|---|---|---|
| Startup | `void Init_<Name>()` | Called once, in ordinal name order, after the window and settings load and before the settings page is built. An exception is shown as an Issue (fails `--check`) |
| Self-test | `Task Check_<Name>()` | Awaited in order at the end of `--check`. Throw to fail; the exception goes to check.log |
| Settings data | `public partial class Profile { public T Field; }` (pc/Profile.cs) | Saved with DPAPI in settings.dat. Public fields with defaults; old files keep the defaults |
| Settings page | `AddSettingsSection(title, order, build, load, save, validate)` | `Func<FrameworkElement> build`, `Action<Profile> load`, `Action<Profile> save`, `Func<string> validate` (an error or null). Core orders: provider 100, dictation 200, instructions 300, toggles 400 to 420. Settings opens with the sections named in `EssentialSettings` (Extensions.cs); the rest show after More settings. To send the person to one of your controls, call `ShowSetting(control)`, not `BringIntoView` |
| Request | `AddRequestFields(Action<RunPlan,Dictionary<string,object>>)` | Add fields; declare each one in Python |
| Review | `AddApprovalLine(Func<RunPlan,string>)` | A paragraph in the approval dialog |
| Before a run | `AddRunCheck(Func<RunPlan,string>)` | Return an error to show as an Issue and not start; may change `plan.Task` |
| Worker events | `On("kind", Action<WorkerEvent>)` | `e.Kind`, `e.Text`, `e.Data` (the whole line) |
| Control lines | `bool Send(string op, Dictionary<string,object> fields = null)` | To the running worker; false when idle |
| Dashboard | `AddDashboardCard(int order, Func<FrameworkElement> build)` | Between the fact line and the activity rows. Wrap in `Ui.Card` (a ruled row, no box) |
| Companion | `AddCompanionCard(int order, Func<FrameworkElement> build)` | Under the reply in the expanded companion; built when it first opens. Wrap in `Ui.Card` |
| Caption | `SetState(source, text, priority)`, `ClearState(source)` | The companion caption shows the highest state. Core: `StateIdle` 0, `StateAttention` 100, `StateBusy` 200, `StateListening` 300 |
| Tray | `AddTrayItem(string text, Action click)` | Above Exit. No tray in `--check` |
| Setup check | `AddSetupCheck(name, order, Func<SetupResult>)` (pc/features/SetupCheck.cs) | A line in Settings, Check setup. Runs on a background thread; return `SetupResult.Ready/Problem/NotChecked(text)` or null when it does not apply. A throw shows as not checked |
| App list | `AddAppTag(Func<Process,string>)` (pc/features/SetupCheck.cs) | A word after an app in the app list ("Notepad · administrator"), or null. The entry behind it stays "notepad   ·   4312 · administrator": code reads the program name from there, and `AppEntry` (pc/features/AppNames.cs) makes the words shown |
| Lifecycle | `TaskStarting` (`RunPlan`), `TaskEnded` (`TaskResult`: Task, Mode, Answer, Outcome done/stopped/failed), `ScopeChanged`, `SettingsSaved`, `AppClosing`, `MarksCleared` (Esc, "clear drawings", a new task), `ConversationCleared` (the plus button), `HomeReset` (Back: the home screen is at its first state again) | C# events: `TaskEnded += r => ...` |
| Dictation | `voiceBegin` (`Func<bool,bool>`), `voiceEnd` (`Func<bool>`), `voiceDrop` (`Action`) | Take over push to talk from Windows speech (Native.cs asks these first). Used by offline speech (`pc/features/OfflineSpeech.cs`) |
| Hands-free answer | `liveAnswer` (`Func<string,bool>`, HandsFree.cs) | Set by a feature whose running task waits on a clarifying question: gets a directed request heard while that task runs, returns true when delivered as the answer. Never called during a review. Approval words are never directed (`Spoken.Classify`) |

Worked example, `pc/features/StepLimit.cs` (pairs with the Python file above):

```csharp
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows.Controls;

partial class Desktop {
    public partial class Profile { public int StepLimit; }   // 0: no limit

    TextBox stepLimitBox;
    TextBlock stepFacts;

    void Init_StepLimit(){
        AddSettingsSection("Most steps per task",500,delegate{
            return stepLimitBox=Ui.TextField("Most steps per task",3);
        },delegate(Profile p){stepLimitBox.Text=p.StepLimit==0?"":p.StepLimit.ToString();},
        delegate(Profile p){int n;p.StepLimit=Int32.TryParse(stepLimitBox.Text,out n)?n:0;},
        delegate{int n;return stepLimitBox.Text=="" || (Int32.TryParse(stepLimitBox.Text,out n) && n>=1 && n<=200)?null:"Choose a step limit from 1 to 200.";});
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            if(cfg.StepLimit>0)request["step_limit"]=cfg.StepLimit;
        });
        AddApprovalLine(delegate(RunPlan plan){return cfg.StepLimit>0?"Stops after "+cfg.StepLimit+" steps.":null;});
        stepFacts=Ui.FactLine();
        AddDashboardCard(500,delegate{return Ui.Card(stepFacts);});
        On("progress",e=>stepFacts.Text=Ui.Facts("This task",e.Text));
    }
    async Task Check_StepLimit(){
        stepLimitBox.Text="500";
        if(ValidateSettings()==null)throw new Exception("Step limit accepted 500");
        stepLimitBox.Text="";
        await Task.Yield();
    }
}
```

## Testing

```
uv venv .venv && uv pip install --python .venv/bin/python -e '.[dev]'   # once
pc/check.sh            # XAML, C# 5 compile check, every test under pc/
pc/check.sh --rust     # also the Rust client tests and the Windows-target lint
.venv/bin/python -m pytest -p no:cacheprovider -q --no-header pc/tests/test_worker.py -k stop
```

- `pc/tests/test_policy.py`: request policy, guarded config, hooks and the control channel, in plain `unittest` so the Windows embedded runtime runs it (`verify.ps1`). Use `Isolated` as the base class for a test that registers hooks: it swaps in an empty registry.
- `pc/tests/test_worker.py`: end to end. The `bridge` fixture (pc/tests/conftest.py, harness.py) builds the Linux `freefall-windows` once and runs `bridge.py` exactly as the UI does, with the fake provider and the client's `--fake` backends.
- `pc/tests/test_tokens.py`: no colour, font, size, spacing or radius literal outside Theme.cs and Ui.cs.
- `pc/fixture_test.py`: Windows only (verify.ps1 `-Fixture`), drives a real Win32 window.

Harness helpers (`harness.py`):

| Helper | What it does |
|---|---|
| `w = bridge.start(scripts=..., features=..., control=..., client=..., env=..., **fields)` | Start a task. Fields override the demo request. `scripts={"demo": reply or [replies]}` scripts the fake model (one reply per turn, the last repeats). `features=[path]` loads extra feature files after the real ones. `control=[{"op": ...}]` writes control lines before the task starts. `client=script_client(dir, code)` replaces the native client with a Python script (POSIX) |
| `w.wait_for(pred, timeout)`, `w.wait_kind("reply")` | Read events until one matches |
| `w.send("op", **fields)`, `w.send_raw(line)`, `w.close_stdin()` | Control lines, and the UI going away |
| `w.finish()` | Exit code; collects all events. Then `w.events`, `w.kinds()`, `w.texts("step")`, `w.stderr` |
| `w.commands()`, `w.results()`, `w.trace(direction, type)` | What the brain sent the client, what the client answered, every message both ways |
| `w.ended()` | Outcome and the names of `FREEFALL_*` and key variables left in the worker |

A Python feature test usually looks like `test_a_test_feature_sees_both_directions` in test_worker.py. A C# feature adds `Check_<Name>()`; the Windows CI runs it in `JumpMaster.exe --check` (pc/SelfTest.cs) after the home, settings, companion, approval, demo and stop checks, which run in the dark and the light palette. Each state is saved as `<look>-<palette>-<state>.png` (states: `home-idle`, `home-running`, `home-done`, `settings-top`, `settings-end` (with More settings open), `companion`, `approval`). `LookBoth` pictures a feature's own window in both palettes from its `Check_` method (`desks-done`, `compare`, `compare-running`, `compare-done`, `update-draft`, `update-correction`, `update-corrected`). check.log gets the visible word count of each. CI renders looks A, B and C (`verify.ps1 -Look B`) and uploads them in `shots/`: that is how a look is reviewed.

## C# 5 only

`pc/ui.ps1` compiles with the .NET Framework 4.8 `csc.exe`, which accepts C# 5. `pc/check.sh` enforces the same on Linux. Not available: string interpolation (`$"..."`), `?.`, `nameof`, expression-bodied members (`=>` on a member), `out var`, auto-property initializers, `using static`, exception filters (`when`), tuples syntax, local functions, pattern matching. Lambdas, `async`/`await`, LINQ, optional parameters and object initializers are fine. Every `.cs` under `pc/` except `pc/check/` is compiled, so a new file needs no build change. A named element in Main.xaml becomes a field through `pc/bind.py`.

## Merge rules

Many features are built in parallel and merged. To keep merges clean:

- Put a feature in new files. Do not edit `App.cs`, `Companion.cs`, `Native.cs`, `Extensions.cs`, `Main.xaml`, `worker.py`, `activity.py` or `request.py` unless an extension point is missing; then add the point in its own commit, append-only, and say so.
- Never reorder, rename or reformat code in a shared file. Append new tokens at the end of their group in Theme.cs; append rows to the tables in this file.
- Pick a settings order, dashboard order and companion order not used by another feature, in steps of 10.
- Prefix your request fields, ops, event kinds, `ctx.state` keys and caption sources with the feature name when the name alone could collide.

## Looks and words

pc/DESIGN.md decides the look and the words; this is how the code applies it. Feature code never writes a colour, font, font size, spacing value, radius or shadow.

- **Tokens** (`pc/Theme.cs`). Nine colours, named by job: `Ground`, `Raised`, `Line`, `Edge`, `Ink`, `InkSoft`, `InkFaint`, `Signal`, `OnSignal` (names in `Token`). One palette at a time for every window, `Theme.Current`: dark or light from the Windows app theme setting (`Theme.Startup`), switched live with `Theme.Use("dark"|"light")`. Code paints with resource references, `Ui.Paint(element, property, Token.InkSoft)`, never with a brush object, so a palette switch reaches every control; Main.xaml uses `{DynamicResource Ink}`. Type: one family, Segoe UI Variable (`Theme.Display` for headings, `Theme.Sans` for the rest; resources `FontDisplay`, `FontSans`): `Theme.Heading` (34, the home screen), `SayLarge` (22, page headings), `Say` (what Jump Master tells you), `Large`, `Body`, `BodyStrong`, `Small`, `Pill`, `Figure` (tabular). Spacing `S1`=4, `S2`=8, `S3`=12, `S4`=16, `S6`=24, `S8`=32; radii `RadiusControl` (4), `RadiusSurface` (8, also the large buttons and the task field, through `Ui.Large`) and `RadiusPill` (half the pill's height, the companion while Live or Drive works); one shadow, `Theme.BarShadow`, under the companion; durations `Motion` (120 ms, words cross-fading) and `Slide` (200 ms, the pill moving or changing width; none with Windows animations off). Named layout values (`RowPad`, `After`, `Above`, ...) are built from the scale. `Theme.TextOn` lists every text colour and its background; tests hold them to 4.5 to 1. `Edge` is the border of a field or menu and `Theme.EdgeOn` holds it to 3 to 1 against `Ground` and `Raised`; `Line` is for rules only.
- **Looks.** `FREEFALL_PC_LOOK=A|B|C` (read once at startup; a design-review switch, not a setting) picks A Checklist (default), B Margin note or C Windows native. A look changes token values only: `LookB` and `LookC` in Theme.cs override `LookA`.
- **Styles** for Button, TextBox, PasswordBox, CheckBox, ComboBox, ContextMenu, MenuItem, ToolTip, ScrollBar and the focus ring (`Focus`) are in Main.xaml and are copied to the application resources at startup, so every window uses them.
- **Kit** (`pc/Ui.cs`): `Ui.Primary` (ink fill), `Ui.Secondary` (bordered), `Ui.Plain`, `Ui.Glyph`, `Ui.Role(button, role)` for buttons declared in XAML or that change role (`RoleLive` is Stop in the signal colour), `Ui.TextField`, `Ui.TextArea`, `Ui.SecretField`, `Ui.Toggle`, `Ui.Choice`, `Ui.Field` (label, control, note), `Ui.Section` and `Ui.Rows` (ruled rows, no box), `Ui.Card`, `Ui.Row` (activity: label, text, optional figure; planned steps in `InkSoft`), `Ui.FactLine`, `Ui.Facts`, `Ui.Note`, `Ui.Text`, `Ui.FieldLabel`.
- **One filled button in view.** Primary is the one main action; while a task is live it is Stop in `Signal`. `Signal` is used only while live: the status line, its dot, Stop and the screen marks. The self-test fails a snapshot with two filled buttons or with the signal colour on an idle screen.
- `pc/tests/test_tokens.py` fails on a literal anywhere else and on low contrast. `token_allowlist.txt` lists what could not move yet, with counts that only go down. It is empty: keep it that way.

Words (DESIGN.md section 4; `pc/tests/test_words.py` checks every string in pc/):

- Sentence case. Numerals for counts ("3 steps"). No exclamation marks, em dashes or ellipses for mood.
- Buttons say what they do ("Save settings", "Share notepad", never "OK"). Labels say what the value is ("Shortcut to talk", not "Hold to dictate").
- One word per thing: task, app, share, model, key, step. A task is a task everywhere.
- Plain and friendly, not hyped and not clipped. No "AI-powered", no "insights".
- First-screen budgets: 40 words on home, 12 in the companion (the self-test counts them).

Less text, fewer boxes:

- Prefer one `Ui.FactLine` ("This task · 3 steps · Guide") to a grid of labelled tiles or chips.
- No helper line that only repeats what the screen shows. A note stays only if it changes a choice the person makes.
- No heading over a single item. No box inside a box: the task field and the companion are the only boxes.
- Show less, done fully. A thin section is hidden, not left half empty.

Honesty:

- A sample looks like a sample. A demo task is marked "Simulated" once, in the figure slot of its Task row, and the status line says "Running offline demo".
- Planned steps are `InkSoft`; steps that ran are `Ink`. A time or count appears only when the worker reports one.
- Unknown is never shown as zero or as done. Leave a value out, or say it is unknown.
- What is shared is said in words: "Nothing shared" when nothing is.
