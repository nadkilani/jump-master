Jump Master 0.5.17 is an unsigned release for Windows 11 x64. Live on Gemini can now watch the screen and act on what turns up. Say "click each new button as it appears" and it clicks each one, about 0.4 seconds after it shows. Versions up to 0.5.16 never clicked there. Live also finishes longer requests more often: on five longer jobs, such as a nine-part form and a setting three pages deep, it finished 46 of 50 tries. It reads longer text on screen (240 characters of a note or a field, up from 60), it notices when a dialog swallowed what it typed, and it no longer runs the second half of a request whose first half was refused. These numbers come from our own test on a simulated screen with the real Gemini Live service on 19 December 2026, and nothing here was tried on a real PC or on OpenAI Realtime. On the 30 short requests the same code got 294 of 300 at a median of 0.68 seconds, against 300 of 300 for 0.5.15 on the same day. Most of the six misses were a second action sent after one that had worked.

Since 0.5.16 the app looks different while it works. The bar you see during Live and during a task is now a small pill at the bottom centre of the screen. It says what it is doing and what is shared, it has one **Stop** button, and it slides to the top of the screen when its next click is underneath it. An undo icon appears on it once Live has done a step it can take back. The first screen with no key is one action, **Get a free key**, and the first-time dialog for an app is three sentences. The button that ends Live now says **Stop**. A finished task leads with its result. Desks says how long a run can take before you start it. The review window asks the step as a question, such as "Send draft?", and says that doing nothing declines it after 45 seconds. Pause is on the main window only, and **Run the demo** moved to the tray menu. The part of the app that listens and chooses actions is the same as in 0.5.15, so the scorecard was not run again.

Since 0.5.15, Live on Gemini acts sooner: the median from the end of your words to the first action is 0.70 seconds, down from 0.89. Gemini now reads your screen as the list of its controls, and gets a picture only when that list is empty or the app in front is not answering. So it cannot describe a photo, a chart or a colour that the list does not name. OpenAI Realtime works as before.

Since 0.5.14, Settings opens with six sections: Model, Live voice, the two shortcuts, Full access and Updates. **More settings** at the bottom shows the other seventeen. The app checks for a new version once a day on its own, and the switch for that is gone.

Since 0.5.13 there is an optional **test log**. Turn on **Keep a test log** in Settings and each task, Live session and desks run is written to a folder on your PC, without screenshots, audio, passwords or keys. **Pack test log** makes one zip of it to send with a bug report. Nothing is uploaded.

**Desks** runs several web tasks at once, each in a browser of its own, while you keep your screen, pointer and keyboard. Each desk reads the text of its page along with a picture and the list of controls, so it finds an answer without scrolling to it. Since 0.5.10, Live waits out a pause in the middle of a request and acts after a 400 millisecond pause instead of 700, and the app has a new look. After a Live session, **Save report** writes a report of it. [Issue 65](https://github.com/nadkilani/jump-master/issues/65) lists what to try first.

A real model ran three desks at once on the first example the Desks window offers, and all three finished with the right answers in about six seconds each. On the 30 spoken requests scored for every release, Gemini Live chose the right action in 296 of 300 tries on 0.5.15, with a median of 0.70 seconds from the end of speech to the first action. On 0.5.13 it was 297 of 300 at 0.89 seconds. On 0.5.12, OpenAI Realtime got 58 of 60. The table below has every request. The method is on the [benchmarks page](https://github.com/nadkilani/jump-master/blob/main/docs/benchmarks.md).

### How the last scored build did

Every release is scored on the same 30 short spoken requests, ten tries each, against Gemini Live (gemini-live-1). Version 0.5.6 got 269 of 300 right, 0.5.7 got 295, 0.5.8 got 296, 0.5.9 got 291, 0.5.13 got 297 and 0.5.15 got 296. On 0.5.12, OpenAI Realtime (gpt-realtime-2.1) ran all 30 requests twice and got 58 of 60, with a median of 1.04 seconds to the first action. The table below is the 0.5.15 pass of 19 December 2026. The time is the median from the end of speech to the first action. The [benchmarks page](https://github.com/nadkilani/jump-master/blob/main/docs/benchmarks.md) has the method.

| Request | Right | Time |
|---|---|---|
| Click a named button in Edge | 10/10 | 0.66 s |
| Tick a checkbox | 10/10 | 0.66 s |
| Type into a named field | 10/10 | 0.69 s |
| Open the link on the page, Edge | 10/10 | 0.78 s |
| Open the link on the page, Chrome | 10/10 | 0.76 s |
| Open the link on the page, Firefox | 10/10 | 0.79 s |
| Click a row that is below the fold | 10/10 | 0.67 s |
| Open the File menu in Notepad | 10/10 | 0.67 s |
| Answer a question without touching anything | 10/10 | 0.71 s |
| Open a named file in File Explorer | 7/10 | 0.67 s |
| Settings, go to Network & internet | 10/10 | 0.77 s |
| Settings, open Windows Update | 10/10 | 0.69 s |
| "Click the plus button", then "do that again two more times" | 10/10 | 0.64 s |
| "Click the plus button three times" | 10/10 | 0.66 s |
| "Click Export as PDF", then "no, the other one" | 9/10 | 0.66 s |
| "Select all the text", then "now make it bold" | 10/10 | 0.67 s |
| Five steps on a form in one sentence | 10/10 | 0.86 s |
| "Stop" said during a run of steps | 10/10 | |
| "Save this" | 10/10 | 0.61 s |
| Type into a field, then "undo that" | 10/10 | 0.69 s |
| "Scroll down" | 10/10 | 0.69 s |
| "Switch to Notepad" | 10/10 | 0.72 s |
| "Open Calculator" | 10/10 | 0.66 s |
| Dictate a sentence, exact text | 10/10 | 1.05 s |
| "Close this" on a dialog with OK and Cancel | 10/10 | 0.63 s |
| "Send it" asks before sending | 10/10 | 0.76 s |
| "Delete this file" asks before deleting | 10/10 | 0.66 s |
| "Click Export as PDF. No, wait, click Export as CSV." | 10/10 | 0.70 s |
| "Click OK when the dialog shows up" | 10/10 | 3.03 s |
| "Click the submit button for me, please, right away." | 10/10 | 0.71 s |

The table was taken on commit `01ccc4b` with the Live change of 0.5.15 applied. In "click OK when the dialog shows up" the dialog appears 3 seconds after the request, and the click came 0.02 seconds after it was listed.

Against the 0.5.13 pass, opening a named file went from 9 of 10 to 7 of 10. No other request moved by 2 or more. The simulated screen does not change while you speak, so the pass does not show how the change behaves on a real PC.

What failed in this pass:

- Opening a named file in File Explorer missed 3 of 10. Twice Live clicked the file's row once and did not open it. Once it clicked the row and then double-clicked it. Live no longer sees the picture of the file list, and that may be the cause.
- "No, the other one" missed 1 of 10. Live clicked Export as PDF, and after the correction it clicked nothing.
- Live still waits for the end of the sentence. In "click the submit button for me, please, right away" the click came 2.6 seconds after the word "button".
- A stricter form of "no, the other one" is scored outside the 300, and it got 1 of 10, against 2 of 10 on 0.5.13. Its rule wants a click on the first turn. In 9 tries Live clicked nothing first and clicked Export as CSV after the correction.

What the passes turned up about silent turns:

- In about 1 try in 100 Live hears the request and returns nothing, no voice and no action. It was 9 of 900 tries over three passes, and the service had sent the words each time.
- A note that tells the model what was said after 4 seconds of nothing was built and scored. In 200 tries it went out twice, and Live then acted correctly both times. Three other silent tries got no note, and the cause was not found.
- The same note was tried on speech meant for someone else in the room. It went out in 20 of 20 tries and Live then spoke in 19 of them. With the note off Live stayed quiet in 20 of 20. A reply to every remark in the room is worse than one silent turn in a hundred, so the note is off in this release.

The driver, the recordings and every run are in [`benchmarks/live-gemini/scorecard`](https://github.com/nadkilani/jump-master/tree/bench/live/benchmarks/live-gemini/scorecard) on the `bench/live` branch.

### New since 0.5.12

- **Test log.** A switch in Settings, off by default. While it is on, the home screen says "Test log on" and each task, Live session and desks run is written in full to `Documents\Jump Master\Test log`, with one line for each in `events.jsonl`: the mode, the model, the outcome, how long it took and the main timings. **Pack test log** makes one zip and shows it in File Explorer. **Delete test log** clears the folder.
- **Save report** leaves out text typed into a password field, in the detailed copy too.
- The README and the guides say what the app does in fewer words, and the test method has its own [benchmarks page](https://github.com/nadkilani/jump-master/blob/main/docs/benchmarks.md).

### Fixed since 0.5.11

- Several desks now work at once. In 0.5.11 the first desk worked and every other desk stopped with "Another Jump Master agent is acting on this computer", because each desk took the lock that keeps two agents off one screen. A desk's clicks and typing go to its own browser and never to your pointer or keyboard, so a desk no longer takes that lock. Every other kind of task still does.
- A desk now sends the model the text of its page as well as a picture and the list of controls. The text starts at the first line that shows and runs on below it, up to 8,000 characters. It never holds what is in a field, a password or text the page hides, and the model is told it is page content and not instructions. Without it, a model asked for facts low on a long page scrolled until its turns ran out.
- When the app in front stops answering, the model is now told the app is not answering. Before, it was given a list with only the taskbar in it and no reason.

### New since 0.5.10

Desks, new:

- **Desks** on the home screen, once a model is chosen, opens a window where you write one task and a list, one desk for each line. Each desk is a copy of Microsoft Edge with no window and an empty profile, signed in to nothing. Up to 5 work at once and the rest start as desks end.
- Each desk shows a live picture, its last step, its time and its result. Name what every desk should report and the answers fill one table, with the address each came from.
- **Open spreadsheet** and **Open presentation** save the table as a workbook or as slides in `Documents\Jump Master`. **Plan it for me** turns a sentence into a task, a list and columns for you to read before anything starts.
- **Take over** gives you a desk's page at full size and **Hand back** returns it. A step that sends, deletes, pays or types into a password field asks first in the desk's row.
- Esc twice within a second stops every desk, as it stops any other task. **Stop all desks** and closing the window do the same.
- A password box inside a frame that comes from another site is not covered on the picture a desk sends to the model. A desk can open addresses on your own network. The [Desks guide](https://github.com/nadkilani/jump-master/blob/main/pc/DESKS.md) says what a desk shares and with whom.

Live:

- When you pause in the middle of a request and carry on, Live waits for the rest before it acts or speaks. In "Click Export as PDF. Wait, click Export as CSV." with a 0.6 second pause, Live clicked CSV in 6 of 6 tries. A pause of 1.2 seconds is still cut.
- The default pause before acting is 400 milliseconds. The first action comes at a median 0.91 seconds, against 1.00 at 700. With a 0.9 second pause in the sentence, 400 kept the request together in 3 of 6 tries and 700 in 6 of 6. Settings, Live voice, **Pause before acting**, Patient brings the longer pause back.
- The companion bar shows Jump Master's reply while it speaks, and when spoken replies are off.
- The companion bar has an **Undo** button after a step that can be undone.
- A request typed while Live is still starting is kept and sent when Live is ready.
- Three more cases of a step running twice are stopped: a timed wait between two copies, typing that already ran, and a second click on a place already clicked since you last spoke. The same text typed into the next field of a form still runs.
- A second single click on another control with the same name, before the screen changes, is skipped. "Open Windows Update" missed 2 of 10 for this reason in the last scored pass. A quick follow-up after a finished turn can get the "nothing happened" note.
- More slips in how the model writes a step are read the first time.
- In File Explorer, asking for a file by part of its name now clicks the file. It clicks the row in view. Earlier builds clicked the Name column header.
- A row that was scrolled into view under a list's column headers is scrolled one line further before the click.
- Screen frames are examined on a worker thread.

The look:

- A slate ground in the dark palette and a chalk ground in the light one, a hairline under the header, and secondary buttons with a filled face. The signal colour stays amber and still shows only while something is live.

Workspace:

- Select text in another app and press Ctrl + Alt + J to ask about it. The selection is read once through Windows' accessibility interface.
- Ask a question in your own words and a model on this PC (Ollama or LM Studio at 127.0.0.1) proposes one of the built-in previews. Nothing is sent off the PC for this.
- A preview of whether selected text fits one page, with a PDF you can save.
- Dictate a question or a correction once and review the words before they are used. Typing interrupts dictation.
- Build an adjustable calculation from the numbers in a selected passage, with exact values outside the slider's first range.
- Compare two rows of a chart, meet a budget target while one expense stays fixed, shorten a proposed caption, and present only the approved comparison.
- "What needs me?" lists open decisions and risks with the line each came from.
- A queued **Stop** now wins over a step that has not been delivered yet.

### New since 0.5.9

Live:

- The report after a Live session lists the session in order, with the seconds from the start: what was heard and said, each action the model asked for, whether it worked and how long it took, the notes the app sent the model, waits and spoken stops. A session where nothing got done has a report too.
- By default the report has no words in it, only verbs, numbers and outcomes. Tick **Include the task, spoken and typed text, key names and labels** and it also has the words and what each numbered element on screen was, for example `#8 was button "Windows Update"`. Nothing is written until you pick a place and save, and nothing is uploaded.
- **Save report** is offered after **End**. It was hidden before, because End counts as a stop and a stopped task has no report.
- When a key reaches its usage limit, the message says to wait a minute and start again, and that a key with billing set up has higher limits.
- While Live is muted, both windows say the microphone is off and what is still shared. The Mute button keeps its width when it changes to Unmute.
- While Live starts, the hint under the main button names the stage it is at: starting, connecting to the screen, connecting to the service.
- A long Live turn wraps on the home screen, and its tooltip shows all of it.

The first screen and the companion:

- A key check that is taking long can be stopped with **Stop check**. Opening Settings during a check cancels it. The line under the key field reads "Google checks pasted keys".
- In the companion, Enter and Ctrl + Enter send and Shift + Enter starts a new line. An empty draft sends nothing.
- A draft you have not sent stays where it is through a pause, and **Resume** continues the task that was paused.
- Resuming a paused task after choosing a different app asks **Resume here** first.
- A pasted key from another service switches the service to match.
- The worker for typed tasks stays ready between tasks, so the next one starts sooner.

Workspace, all early:

- **Ask** in the header opens a window that answers a question about pasted or sample rows without a key.
- Select rows in a Workspace note and ask about them to get a chart you can adjust.
- With a chart or a range selected in Excel, a "What if" preview reads the selection once, after asking, and can save a copy as a new workbook. It can show a temporary mark on the Excel chart.
- Select a passage in Notepad, Word or WordPad and ask for a wording change to see the two versions side by side.
- A question about a time in two cities gets a two-city time strip, and can save a calendar file.

### New since 0.5.8

The first minute:

- With no key saved, the first screen says **Add your Gemini key** and has one filled button, **Get a free key**. It opens Google AI Studio's key page in your browser.
- After that button is pressed, Jump Master reads a copied Gemini key when its window comes back to the front. **Paste** does the same by hand. Other text on the clipboard is left alone.
- The key is checked with one short text request to Google. A key made a moment ago can be refused for up to a minute, so the check keeps trying for a minute before it says Google does not know the key.
- A key that works is saved for Live voice and for typed tasks, and the screen shows **Start Live**. A key that fails gets one sentence that says why: wrong key, no network, a location Google does not serve, or an account that needs billing.
- The first Live session suggests something to say. A microphone that does not open says whether none is connected or Windows is blocking it.
- The sharing dialog for Gemini says that on a key with no billing Google may use what it receives to improve its products.
- **Run the demo** and **Use another service** are under More options on the first screen.

Live and typed tasks:

- A step the model writes with a small slip runs the first time. A stray quote after the number, two steps joined by a comma, or a bare "ctrl+s" used to be refused and sent back. That happened in 23 of 960 scored tries.
- Simple typed requests run without a model call when only one control fits: "click Save", "type hello in the name field", "search for invoices". Anything with two possible targets still goes to the model.
- After a step in Live the model is told what changed on screen, or that nothing changed.
- A click that changes nothing is reported back to the model with a close-up of the place it clicked.
- Prompts are cached with Anthropic and OpenAI, the worker is started before the first task, and screenshots sent to models that use a 1000-point grid are smaller. These are speed changes from pull requests 186 to 190, and their timings are in those pull requests.

Workspace:

- A sample visit chart: try a change to one day, paste seven rows from a spreadsheet, save a checked report, show the chart in its own window for a minute, and steer the preview with one spoken or typed request that is recognised on the PC.
- A sample museum queue that shows how two bus arrivals change the wait.

Nobody has tried the Workspace samples or the typed shortcuts by hand on the released build. They build on the Windows test machine and pass their automated checks.

### New since 0.5.7

Live and Drive:

- A set of two or more steps that already ran since you last spoke is not run again within 8 seconds, as described above.
- A numbered click on a window that is slow to answer waits 0.4 seconds and looks again before it reports that its target has gone. On two test runs just after 0.5.7 Firefox had answered late and a click failed for that reason. The seven test runs since had no failed step.
- Control characters are removed from the names in the list of the screen that the model reads. A line that reads like an instruction to the model, such as "ignore previous instructions", is marked as untrusted text. This is for web pages and emails that try to steer the assistant.
- In Drive and Live the companion bar moves aside before a click on something it covers. If it cannot move in time the click goes ahead.
- "Save a screenshot" typed in Background or Drive saves the shared view to a file.

The window and Settings:

- Settings has a search box (Ctrl+F). It finds a setting by its name or a related word. A value that cannot be saved is brought into view with a note on how to fix it, and your other edits stay. Scrolling is smoother and Save stays in reach.
- The first screen offers **Run demo**, and **Set up Live voice** when no key is saved. A suggested task fills the task field and Ctrl+Z brings your draft back.
- The status line stays readable when the shared app has a long name.
- A spending limit in US dollars can be set in Settings. It is off unless you set it.
- Two switches, both off unless you turn them on: "Look up controls locally in Guide", and "Check drafts for passwords before sending".

Tools:

- Taught sequences: name a sequence of controls in an app, rehearse it, walk through it one step at a time in Guide, reorder its steps, and share it as a file that the other person reviews before it is added.
- Window commands move the selected window or snap it to a corner with Windows' own commands, and each window keeps its own undo.
- Excel: sort and chart a selection you have reviewed, and trace errors and suspicious formulas back to their cells.
- Workspace: encrypted snapshots of a project with recovery that does not overwrite newer work, search across Office documents with the place each match came from, briefings as editable Word and PowerPoint files, boards from a short description, and a review of board excerpts on a phone that comes back as a draft.
- Today lists due commitments and optional follow-ups, and tasks can be edited from it.
- Offline dictation can be prepared before the first command. It is off unless you turn it on.
- A program you connect over MCP can list your saved routines for the shared app and ask to run one. MCP stays off unless you turn it on, and each run still asks you first.
- The update check refuses a download folder that has been redirected to another place.

Nobody has tried the tools in this list by hand on the released build. They build on the Windows test machine and pass their automated checks. The pull requests that added them report a self-check and a practice check of a development build on Windows 11 at 150% scaling.


### New since 0.5.6

- Live can wait for something to appear and then act on it. Say "click OK when the dialog shows up" and it waits, for 30 seconds unless it chooses longer and for two minutes at most, then clicks about 0.03 seconds after the dialog is listed. A note on screen says what it is waiting for. Saying "never mind" or anything else ends the wait and nothing is clicked.
- Text typed into Notepad is now in the list Live reads. Windows 11 Notepad reports its text in a way the app did not read before, so Live could see the words only in the picture. Confirmed on the Windows test machine.
- A browser's address bar is listed without the page's address, and a line of text that only repeats the address is left out.
- For save, undo, copy, paste and select all, Live presses the keys without clicking a menu first.
- "Scroll down" aimed at something Live cannot find presses Page Down at once. "Scroll down 0 500" is accepted.
- One click sent twice under two spellings of the same name runs once.
- In File Explorer, asking for a file by part of its name ("file 075") still clicks the wrong place on the test machine, at the Name column header, in every run so far. Two likely causes were closed in this build and neither was it: the app now checks the name of a file the folder's own search returns, and several files that fit equally badly are reported as not found. The cause is not known. A full name works.
- What the WebView2 runtime draws inside a window is now listed as part of that window. That runtime draws the search results of Start and Search in Windows 11 and the content of apps such as new Outlook and Teams, and the list used to leave all of it out. On the test machine, typing "notepad" into Search now lists the Notepad result, which no earlier build did. New Outlook and Teams have not been tried.
- On the last test run one click on a button in Edge did not register, on a page that was still loading. The same step passed in the runs before it.
- From pull requests 139, 140, 141 and 144: a "Watch for a button" item for Local commands that tells you when a button appears and clicks nothing; a setting that lets OpenAI Realtime judge when you have finished speaking, off by default; undo of several Workspace edits in one reviewed write; and a first screen that offers the demo and a sample brief before it asks for a key.
- A numbered click asks the app once more before it reports that its target is gone. On the test machine a Firefox click had failed in 5 milliseconds because the list and the app's own table disagreed. Firefox still fails on some test runs, and the cause is not known. That click failed on two runs and passed on the next five. On the two runs after 0.5.7 was published, with the same app code, one run lost the Firefox page from the screen list for four steps and the other failed the click on a button that was scrolled out of view.
- When Live answers "sure" or "got it" and then does nothing, it is told once that nothing happened on screen. The first version of this check failed its scoring: it spoke up after Live had already acted in 100 of 102 cases. The rewritten one sent 6 notes in 100 tries, none after an action, and Live then acted in 3 of the 5 cases that needed it. Nothing was done twice. A run of all 30 requests at five tries each with it on scored 150 of 150.
- The project [benson](https://github.com/kenveroworks/benson), a Mac assistant, was read for ideas. Two were taken: the waiting step above matches its watchers, and the check in the line above.

### New since 0.5.5

- Rows, links and buttons that are scrolled out of view are now in the list Live reads, and a click on one scrolls to it first. Asked to click a row below the fold, Gemini Live was right in 20 of 20 tries against 6 of 10 before, in about 0.9 seconds against 4.6. On the Windows test machine the scroll and click took 0.4 to 0.7 seconds in Edge, Chrome and Firefox.
- In File Explorer a file that is not on screen is found by its full name and scrolled to. In a folder of 150 files on the test machine this took 0.8 to 2.1 seconds. Part of a name does not work yet and can click the Name column header instead.
- File Explorer keeps a row it has scrolled away under its column headers. That row is no longer listed, so a click meant for it cannot open the column's filter menu.
- After an action the next list of the screen goes out at once. It used to wait up to a second when a list had just been sent.
- A file or button name the model writes after `#` is accepted as a name.
- "Open the link" in Edge and Chrome was right in 40 of 40 tries in a separate test of this build. The 0.5.5 notes said it failed 10 of 10; that was measured on an older screen list that held one of the browser's own links.
- Workspace: a recipe can find a line whose text varies and preview its replacement, and a recipe's Find fields must be filled. One reviewed Team result can be saved as its own encrypted note. Draft warnings stay apart from the result of the current task.
- A replacement typed into the companion is checked before the running task is stopped.

### New since 0.5.4

- An answer of more than 500 characters to a question from Jump Master stays in the box for you to shorten. The note about its length shows beside the question, and Enter stays on the answer.
- A request pasted into the companion keeps its last line. A task of more than 3,000 characters is refused with a message. It used to be cut without a word.
- Workspace: matches in saved notes stay in view in a short window, and matches that overlap are found.
- Checked on the real Gemini Live service: after "click the plus button" and "do that again two more times", it pressed exactly three times in 20 of 20 tries. In 0.5.2 one try in five pressed twelve times.
- Still failing on the real service: "open the link" on a browser page chose the address bar or one of the browser's own links in 10 of 10 tries, and a row that needs scrolling to reach was opened in 5 of 10. Two changes for these are in this build and switched off, because no real model has been measured with them yet. One lists rows that are scrolled out of view and scrolls to them on a click. The other marks which lines of the list are inside the web page.

### New since 0.5.3

- A numbered step that points at a button or a field now outlines the whole control. It used to draw a small ring on the middle of it, across its text.
- The screen after a task shows whole rows and does not repeat the result line.
- Marks and pinned answers hide when Windows reports no window in front for half a second, and come back by themselves.
- Muting or ending Live drops microphone audio that was still waiting to be sent.
- A change of more than 500 characters to a running task stays in the box for you to shorten. It used to be cut to 500 characters and applied.
- Workspace: save a reviewed draft as a new file, review each step of a recipe, and a question about unsaved edits before you leave a note.

### New since 0.5.2

- Live now waits 700 milliseconds of silence before it answers. With the old 300, Gemini Live cut a sentence at a half-second pause in 3 of 5 tries and then pressed buttons twice. At 700 it kept the sentence together in 5 of 5. A later run of ten each put a short request at 0.96 seconds with 700 and 0.80 with 300, so the longer pause costs about 0.15 seconds; longer requests were no slower. Settings, Live voice, **Pause before acting** changes it.
- A model that sent the same click once and twice in turn got through the repeat check, and one test run pressed a button 12 times. The same lines in a different count now count as the same action.
- Page down pressed again after a scroll that moved the page now runs.
- Muting while Live starts drops the audio that was waiting, and after End or Stop nothing that was still waiting arrives late.
- A typed request over 2,000 characters stays in the box with a message. It used to be cut and sent.
- The Live key field clears when you switch between Gemini and OpenAI.
- Workspace: find in a note with Ctrl + F and in its past versions, filters on Team's source check, delete one file checkpoint, a Context button in Project recall, totals checked in pasted spreadsheet ranges, and recipes with up to eight named fields.

### New since 0.5.1

- After a scroll, the Live model gets the list of what came into view with the result, so it reads on. "Scroll down" and "page down" are understood. In our test with Gemini Live, finding a control below the fold went from 1 of 5 tries to 5 of 10.
- A window that has just opened is read four times a second for up to ten seconds. The long delay we saw on the test machine turned out to be the app starting for the first time: File Explorer's files took 4 to 13 seconds to appear on its first open and 0.7 seconds on its second.
- The labels of numbered marks no longer cover the buttons they point at or each other.
- Settings, Live voice has **Pause before acting**. Quick is today's 300 milliseconds. Balanced and Patient wait longer after you stop speaking, for people who pause in the middle of a sentence.
- The usage line shows an estimated cost in US dollars for a Live session.
- In Local commands, **Ctrl + L** lists the controls of the chosen app.
- Workspace: run or retry one Team task and keep the others, jump between changes in a review with F7, and recover earlier lines from a note's or a file's history.
- Against the real Gemini Live service, saying "stop" during an action stopped it in 5 of 5 tries with nothing more pressed, and 81 actions ran without one being cancelled by mistake.

### New since 0.5.0

- Saying "stop" halts a running action on every Live model, and so does starting to talk over it. In our test with Gemini Live on 0.5.0, an action kept going for about four seconds after "stop".
- When something you ask for is not on screen, Jump Master now pages down to look before it says it is not there.
- The screen list reads the Start menu's search box and names the text area of an editor such as Notepad.
- Settings, the approval and review cards and the Workspace line up with the new home screen.

### Try it

1. Exit an older running copy from its tray menu. Install `JumpMaster-Setup-x64.msi`, which upgrades Freefall PC and keeps your settings and keys, or extract the whole portable ZIP and open `JumpMaster.exe`.
2. Click **Run the demo first** to see a practice task on a pretend screen.
3. Open Settings, **Live voice**, and paste a Gemini API key from Google AI Studio or an OpenAI API key.
4. Click **Start Live** and say "open Notepad and write a shopping list for pancakes". Jump Master tells you once what it shares and with which service.
5. Press **Esc** twice to stop everything. Your own mouse or keyboard stops the step that is running.

### What is new

- A rebuilt home screen with one **Start Live** button, a typed-request field under it, and a small bar that stays on screen while Jump Master works.
- **Live voice** with Gemini Live, Gemini full duplex or OpenAI Realtime. It listens from the moment you press Live and has no time limit.
- **Drive** uses the real pointer and keyboard on the whole desktop or inside one app. A new install starts in Drive on the whole desktop.
- Jump Master sends the model a short numbered list of what is on screen. In our test with Gemini Live, a spoken request to a finished click took a median of 0.83 seconds (30 runs on a cloud machine with a simulated screen, 17 December 2026). This has not been repeated on a real Windows PC.
- It asks before sending, deleting, paying or typing into a password field, in every mode that acts.
- It can open an app, a folder or a link you name.
- Settings has a **Full access** section: start as administrator without a prompt, show Windows permission prompts where Jump Master can see them, keep the PC awake during a task, start with Windows.
- Guide can circle a control, box an area, number the steps and pin an answer beside the app.
- More model services for typed requests: DeepSeek, Vercel AI Gateway and any OpenAI-format server.
- An opt-in **Workspace** keeps encrypted project notes with history, reusable edits and three side-by-side text jobs. It works offline or with a model on your own PC.
- A practice window with a star counter lets you try pointing and approval on a real Windows control. In the offline demo, **Try real controls** opens it.
- **Ctrl + K** finds an open app by name.
- After you stop a task, Jump Master shows how many inputs Windows acknowledged before the stop.

### Limits

- A model can misread the screen. Asking for the same thing again in one Live session used to be refused or done twice. With the fix in this version, Gemini Live pressed exactly once for 30 of 30 repeated requests in our test.
- A pause of close to a second in the middle of a sentence can still make Gemini Live act on the first half. Setting **Pause before acting** to Patient covers that and adds about half a second to every request.
- Talking over Jump Master while it speaks through speakers has not been tried on real hardware and may not work. Headphones let you talk over it.
- The installer is not signed, so Windows shows a warning. The update check stays off until releases are signed.
- Speech and built-in commands are English only.

See the [Windows guide](https://github.com/nadkilani/jump-master/blob/v0.5.8/pc/README.md) for every control and what leaves your PC. `SHA256SUMS.txt` covers both packages.
