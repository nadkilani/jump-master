# Jump Master 0.5.36 for Windows 11 x64

Ask [Gemini Live](#live-voice) about a chart as it changes. Use [Desks](#desks) to check several websites at once and review the answers that need attention.

[Download the installer](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/JumpMaster-Setup-x64.msi) · [Portable ZIP](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/JumpMaster-Portable-x64.zip) · [SHA-256 checksums](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/SHA256SUMS.txt)

## The Windows warning

Jump Master is not signed yet, so Windows does not know who made it and warns the first time.

1. **Edge** may say the file isn't commonly downloaded. Open the **…** menu beside it, choose **Keep**, then **Keep anyway**.
2. A blue box may say **Windows protected your PC**. Choose **More info**, then **Run anyway**. A school or work PC may not offer that: ask whoever looks after it.

Do this only for a file from the links above. To be sure it is ours, compare its SHA-256 checksum with the list.

## Quick navigation

- **Getting started:** [First run](#first-run) · [Models and services](#models-and-services) · [Live voice](#live-voice) · [Desks](#desks) · [The floating companion](#the-floating-companion) · [Keyboard shortcuts](#keyboard-shortcuts)
- **Safety and control:** [Drive](#drive) · [Hidden apps and password fields](#hidden-apps-and-password-fields) · [Usage and the usage limit](#usage-and-the-usage-limit) · [Time limit](#time-limit) · [Full access](#full-access)
- **Workflows:** [Local commands](#local-commands) · [Routines](#routines) · [Carry items to another app](#carry-items-to-another-app) · [Local MCP client](#local-mcp-client) · [Jump Master workspace preview](#jump-master-workspace-preview)
- **Help and building:** [Troubleshooting](#troubleshooting) · [Limits](#limits) · [Developer rebuild](#developer-rebuild)

## Keyboard shortcuts

| Shortcut | Where | What it does |
| --- | --- | --- |
| **Esc twice** (within 1 s) | While a task or Live runs | Stops the task or ends the Live session. It does not work over an administrator window |
| **Up** | In an empty task box | Brings back what you asked before; **Down** goes the other way. Kept in memory only. **Clear activity** and closing the app forget it, and text that looks like a password or a key is not kept |
| **Ctrl + Space** | Anywhere while Jump Master runs | Opens the companion. Settings can change the shortcut |
| **Ctrl + K** | Main window or companion | Jump to an open app by its name, program name or process ID without losing your draft |
| **Ctrl + L** | Empty task box, Local commands | Lists the controls of the chosen app |
| **Ctrl + 1** to **Ctrl + 5** | Empty task box, Local commands results | Points at a numbered control in Guide |
| **Enter** | Task field | Sends the task. The sharing notice comes first when it is needed |
| **Esc** (once) | Companion | Leaves a typed draft in place instead of dismissing it |

## Upgrading from Freefall PC

Close the old app before installing Jump Master. The per-user MSI replaces the previous installation: it moves from `%LOCALAPPDATA%\Freefall PC` to `%LOCALAPPDATA%\Jump Master`, and the Start menu entry is now Jump Master. **Finish** on the installer's last page opens the app. Saved settings and keys stay where they were, in `%LOCALAPPDATA%\FreefallPC`, which keeps its old name on purpose. The old sign-in shortcut goes with the old app, so turn on "Start in the system tray when I sign in" again if you used it. If you turned on Run as administrator, Jump Master asks Windows once more at its first start from the new folder. The hands-free wake phrase is now **Jump Master**. Older portable folders can be retired after you confirm the upgrade.

## First run

1. Open the app. Start JumpMaster.exe from the unpacked portable folder, or install JumpMaster-Setup-x64.msi and open Jump Master from Start. If you use the portable folder, keep the runtime folder, JumpMasterPractice.exe and freefall-windows.exe beside JumpMaster.exe.
2. Add a Gemini key. With no key saved, the first screen says **Add your Gemini key**. **Sort my Downloads into folders** below it already works: it needs no key and sends nothing. Click **Get a free key** and Google AI Studio opens in your browser. Sign in, accept Google's terms and copy the key it shows. Come back to Jump Master. It reads a copied Gemini key when its window comes to the front, and **Paste** does the same by hand. Anything else on the clipboard is left alone. Jump Master then checks the key with one short text request to Google. That takes a few seconds, and up to a minute for a key made a moment ago, because Google can refuse a new key at first. A key that works is saved with your settings, encrypted by Windows for your user, and is used for Live voice and for typed tasks. Google gives the key at no charge with daily limits. With no billing set up on the key, Google may use what it receives to improve its products and people there may read it.
3. Click **Start Live** and say what you want done. The first time, a dialog says what is shared and with whom. The first session suggests something to say. If the microphone does not open, the activity says whether no microphone is connected or Windows is blocking it, and you can type requests until it is fixed.

The demo needs no key. While no key is saved, right-click the Jump Master icon in the notification area and choose **Run the demo**. It uses a simulated screen, simulated input and a fixed script, and sends nothing. **Use another service** opens Settings, where the steps below apply. Versions up to 0.5.8 opened on the demo and had the key field in Settings under Live voice.

4. To use another model, click the service name at the bottom of the window or the gear to open Settings. **Local commands** handles simple tasks with no model and no network. For tasks that need ordinary language or reading the screen, choose OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, Vercel AI Gateway, Ollama, LM Studio, a custom server or your ChatGPT plan (see Models and services). Replace the suggested ID with a model that can read images and that your account or server actually serves. Hosted models need their own API key and may charge you. Local servers use localhost on port 11434 for Ollama or 1234 for LM Studio.
5. Choose what to share. Open an app with nothing private in it, click refresh, and select it in the list. The number beside the name is its process ID. Sharing one app can include every visible window of that app. If several copies are open, Jump Master keeps to the copy you selected, and a closed or replaced copy is never swapped for another. Restore a minimized window before sharing it. Windows Terminal cannot be chosen. Store apps that Windows draws inside a shared frame, such as Calculator and Settings, cannot be chosen. **Whole desktop** shares the display with the window in front, on any of your displays, including other applications.
6. To be careful, start with **Dry run** and a request like “Find the Name field and show me the steps to fill it.” Read the sharing dialog before you approve it. A real session can send screen images, the text of the app's controls and your request to the provider you chose, even in Dry run. Keep sensitive windows closed. Password fields are blacked out in every screen image and their values are left out of the text, but only in apps that mark them as password fields. Other secrets on screen can still be sent (see Hidden apps and password fields).
7. Move on to Guide or Background when you are ready. **Guide** explains and points, and never types or clicks. **Background** can type and press controls in the one app you selected without moving your mouse, and it asks for permission for each task. With Word, the task lends Word the keyboard, so that the text lands where your cursor is in it. Jump Master's window stays in view and takes the keyboard back for a question and at the end, if Windows allows it. While Word has it, click in Jump Master before you type there. **Drive** uses your real mouse pointer and keyboard, on the whole desktop or in one app (see Drive). When a step needs your approval, a review window appears beside the app. It shows the step, where it goes (recipient, address or path, when Jump Master can tell) and up to five visible fields with their names, never password values, and says when fields are missing from it: more than five, private ones, or ones it could not read. When a step sends something and no field names who receives it, it says that too: some mail pages show the recipients in a way Jump Master cannot read. If the app is minimized or not on the main screen, the review appears by Jump Master's own window instead and says so. When the screen seems to show something else than you asked for, such as 8 days off instead of 5, the review starts with "The screen may not match what you asked for." Jump Master learns that with one small extra request to the task's own model, which can miss a mismatch or be wrong, and which it does not make for models on this PC, ChatGPT plans, Live or a shared whole desktop or display, nor when you set a usage limit. Check the step and the fields against the app, then choose Allow once, Decline or Stop task. In Drive, and in Background while Word has the keyboard, the review does not take it: answer with the mouse. No answer is a no: after 10 minutes, or 45 seconds where a change on the screen could not be noticed (the whole screen, Live, or an app that does not list all of its controls). A changed screen or an expired review needs a fresh request.

Choose Local commands and an app. Try **List controls** or **Find controls save**. Selecting an example fills the task field. Press **Ctrl + Z** before sending to restore your previous draft.

## What you can ask

The home screen suggests two requests that fit the app you chose: other ones for your mail than for Word. **See all**, or typing `what can you do`, lists everything with its own words. Choose one and it goes into the task field, where you can change it. Nothing is sent until you press Enter.

## Find a setting

Open Settings, press **Ctrl + F** and try “mic”, “pointer marks” or “budget”. Jump Master searches section names, field labels and related words on this PC. The search skips text you entered, including keys, instructions and notes.

Press **Enter** or **Down** to reach the first matching control. **Esc** clears a search and takes you back to your previous position. With search clear, **Esc** has the same effect as **Cancel**. **Ctrl + S** saves all settings, including changes outside the search results.

## Models and services

- **Choose a model** lists suggested IDs marked not checked. For OpenRouter and Vercel AI Gateway it can also load the provider's public model list, only when you ask. That request sends no key, task or screen, and the list is saved with its date for offline use. A model is marked tested with Jump Master only after someone has run a task with it.
- **Custom server** takes an OpenAI-compatible address: https://, or http:// on this PC only. A key is saved for the address it was entered with. If the address changes, enter the key again. Keys are never sent to another host, and redirects are not followed.
- **Model speed** set to Fast asks Claude models that document the setting to think less. Other models run at their default. It does not change how fast Jump Master clicks or types.
- **Step checks by** chooses who checks each step and whether the task is done. The offline check is the default. A model can only make Jump Master ask you more often, never less. A model on another service receives your task and screenshots, and the sharing dialog names its host before the task starts.
- **Pointer server** is optional and is used only when you share one app. Use wss://, or ws:// on this PC. It receives images of that app only.
- **ChatGPT plan (Codex CLI)** uses the Codex CLI you installed and signed in to with `codex login`. Jump Master never installs, updates or downloads it and never reads its sign-in. It runs only codex.exe from its usual folders or an absolute PATH folder, and only when no other account can change the file or its folders. Codex runs with its shell, web and other tools turned off. Every line it returns goes through the same safety gate and mode limits, and any other tool stops the step. Use **Check sign-in** in Settings to see whether Codex was found and how it is signed in.

## The floating companion

Press **Ctrl + K** in Jump Master to find an open app by its name ("word"), its program name ("winword") or its process ID. Press Enter on a single match, or use the down arrow and choose a result. Escape cancels the search. Picking an app keeps your draft and starts no task.

Press **Ctrl + Space**, or choose **Open companion** in the tray menu, to bring up the companion. The tray menu shows the active shortcut. If another program has claimed Ctrl + Space, Jump Master tries Ctrl + Shift + Space and then Alt + Shift + Space. To pick another one, go to Settings, **Shortcut to open the companion**: choose a preset, record your own, or choose tray and button only. Jump Master refuses a shortcut that uses Esc, Ctrl + Enter, Ctrl + D, the talk shortcut or a common Windows shortcut such as Ctrl + C, and says why. Settings refuses one that another program already owns. If a program takes it later, the home screen says so; the tray menu always works and shows the shortcut. One Esc leaves a draft with text where it is. Esc twice within one second stops a running task.

- Drag the orb toward a top corner to dock it. Click it or the chevron to collapse and expand. Use the square to stop, X to minimize when idle and the pop-out icon to return to the main window.
- Press Enter to submit. Ctrl + D or the microphone button toggles local dictation, in the companion and the main window. The microphone stops after 45 seconds at most. Review the draft before submitting.
- Expand a running task to type a change. In Background and Dry run, Enter changes the steps still to come (see Change a running task). In Guide, Enter stops the old task and asks for fresh approval. A stopped task may already have made changes. Jump Master never rolls those changes back automatically.
- Model sessions can include recent requests and short results for up to ten minutes on the same provider, model and target. Scope changes, Settings, the plus button and Clear reset this in-memory context. The model may receive these notes and your optional custom instructions. Keep secrets out of both.
- Say or type “clear drawings” and submit to dismiss arrows. Guide can display several named pointers at once on the shared display. Labels expire after 12 seconds.

## Check setup

Settings, **Check setup**, checks what a task needs before anything is shared: the installed files, one-app sharing on this Windows build, the keyboard hook behind Esc twice, the speech language and microphone, the local model server when you use Ollama or LM Studio, and apps that run as administrator. Each line says what is wrong and the one thing to do. A check that could not run says "Not checked", never "Ready".

**Test model connection** sends one short text message to the model you chose, with no screenshot, and only when you click it. A hosted model may count a few tokens. The key never appears in its answer.

New Google Gemini profiles start with `gemini-3.5-flash`. If your saved `gemini-2.5-flash` returns a model error, open **Choose a model**, select `gemini-3.5-flash`, then use **Test model connection** before saving. Jump Master keeps your existing selection until you change it. The direct Gemini setting is separate from OpenRouter and Live voice.

An app that runs as administrator is marked "administrator" in the app list. Jump Master refuses a Background task in it, because Windows blocks its clicks and typing there and Esc twice is not heard. Dry run and Guide still work.

## Notes for one app

Settings, **Notes for one app**, keeps up to 5 short lines for each of up to 10 apps, such as "Save as plain text" for notepad. Pick the app by its program name, or choose **Another app** and type its name. The notes go to the model only with a task shared with that app, matched by its program name, never by a window title, and the review before the task says they are sent. They go to model services only, not to the offline demo or local commands. They guide the model and nothing else: a note cannot approve a step, skip a confirmation or change what is shared. They are saved with your other settings, encrypted for your Windows account. Leave out passwords and keys.

## Task report

If a model finishes an action and the engine cannot confirm the result, Jump Master labels the reply and saved report as unchecked. For a single app, choose **Inspect in Guide** to ask the model what is visible now. This starts a fresh read-only request using the same service, which may cost money. It leaves out the previous reply and keeps you in Guide. A second reading can still be wrong.

After you stop a Background or Drive task, the main window and expanded companion show how many inputs Windows acknowledged before the stop. Unconfirmed inputs might still have reached the app. An acknowledgement does not prove the result, and Stop cannot undo a change.

For an unchanged request in a single app, **Edit in dry run** puts the request back in the empty task box and switches to Dry run. Nothing runs until you submit it. Check the app and remove any steps already completed. Starting another task, changing apps, saving settings or clearing activity discards the offer.

After a task finishes or fails, the home screen shows how long it took on one line: screen to model, model to first step, and app response ("not known" when nothing measured it). **Save report** shows the report first, then saves one text file where you choose. It lists the steps, problems, mode, model service, model name, versions and the timing of each step. By default it leaves out the task, typed text, key names, labels and window titles; tick the box to include the task and the steps in full. Screenshots are never in it. Nothing is written until you save, and nothing is uploaded. A stopped task has no report.

A Live session has a report too, offered after **Stop**. It lists the session in order, with the seconds from the start: what was heard and said, each action the model asked for, whether it worked, the notes the app sent the model, waits and spoken stops. By default the words are left out. With the box ticked it has what was heard and said, the steps in full and what each numbered element on screen was.

### What was sent

After a typed task with a model, **What was sent** under the activity shows what left your PC for the model service: each picture and the words of each request, as they were sent. Passwords and hidden apps are already blacked out in the pictures, as they were when they went. Use it to see whether something you did not want to share was on the screen.

- It is held in memory only, for the last task. It is gone when the next task starts, when you clear the activity and when Jump Master closes. Nothing is saved or uploaded. The newest 40 pictures are kept.
- A stopped task has it too.
- Words that went with an earlier request of the task are shown once. A picture that went again is named, not repeated.
- It does not cover Live voice, desks or the Workspace. When a second model can check steps, as it does with an OpenAI key by default, or a pointer server is set, the window says that what went there is not shown.
- A request that the service did not take is listed too, and one that was sent again is listed once. With the ChatGPT plan, the Codex CLI may add words of its own that Jump Master does not see.

### Test log

Turn on **Keep a test log** in Settings to record how Jump Master works on your PC. While it is on, the home screen says "Test log on", and each task, Live session and desks run is written in full to `Documents\Jump Master\Test log`, with one line for each in `events.jsonl`. Screenshots, audio, password fields and likely keys are left out. **Pack test log** makes one zip next to the folder and shows it in File Explorer, ready to send with a bug report. **Delete test log** removes the folder's files. Nothing is uploaded.

## When Jump Master asks a question

If a task is missing a detail, such as what an email should say, Jump Master asks instead of guessing. The question appears as its reply, the task stays open, and the home screen and companion say "Waiting for your answer" with the task and the time left to answer (2 minutes). Type a few words and press Enter or **Send answer**; in a hands-free session, say "Jump Master" and the answer. The answer goes to the same task, with the same model, mode and app, and nothing new is shared. It only fills in the detail: it never approves a step, and sensitive steps still get their own review. Nothing is clicked or typed while Jump Master waits. **Stop** cancels the task, **New task** stops it and clears the field, and no answer in time, choosing another app or closing the app stops it.

## Hear the answers

Settings, **Read replies aloud with Windows speech**, reads out replies and questions, for tasks you type too. It also says when a step waits for your answer and when a task did not finish, so you can look away while it works. It uses the voice that Windows has: nothing more is sent, and it costs nothing. It is off until you turn it on.

Web addresses are read as the name of the site, and a long answer stops after about a minute; the rest is on the screen. A new task or your answer to a step stops the voice, and so does **Esc** in the main window or the companion. In the window of a step, Esc declines it. The voice never says what a step is about: look at its window to allow it. Steps on a desk are not announced. Anyone near you can hear it. Live has a voice of its own, so this one is quiet there.

## Time limit

A task runs for up to 2 minutes unless you choose 5, 10, 15 or 30 in Settings, **Time limit per task**. A longer limit means more screenshots sent to the model, and the review before the task says how long it may run. While a task runs, the home screen and companion show the time left. 30 seconds before the end they offer **Add 2 minutes** (your limit). At the end, the next step waits 20 seconds for it; then the task stops between steps, with no half-typed text or held keys, and lists the steps that ran. No task runs past 30 minutes in all. Waiting for you to answer a review takes nothing from this time. Stop, Esc twice, locking the PC or closing the shared app still end a task at once.

## Routines

After a Background task in one app finishes, the home screen offers **Save as routine**. It shows the steps first (for example `Press button "Export"`) and a name you can change; nothing is kept until you choose **Save routine**. If a routine for that app already has the same words, it is not saved and the dialog names that routine. A routine keeps your task in your own words, including any word it typed for you, and each step as the kind of control and its name. It never keeps screen positions, screenshots or other text in the app. A task that typed into a password field or anywhere but a search box, or that needed a step Jump Master cannot name, offers no routine. Routines are saved on this PC in `%LOCALAPPDATA%\FreefallPC\routines.dat`, encrypted for your Windows account.

To run one, type `run` and its name ("run weekly report") on the home screen or in the companion. It is a new task: you approve it as usual, and the same step checks, confirmations, Stop and Esc twice apply. It runs only in the app it was saved for, in Background or as a dry run, never in Guide. Before each step Jump Master checks the control again on a fresh screen and waits up to about 5 seconds for one that is slow to appear; if it changed or is gone, the routine stops there and says which step, without guessing and without asking a model. It also says what already ran, so you can ask for only what is left as an ordinary task; the task field then stays empty, so Enter cannot repeat the finished steps. If the app does not confirm a step, Jump Master says that it may have run: look in the app first. A dry run presses nothing, so it stops at the first control that only appears after an earlier step. Settings, **Routines**, lists them to rename or delete (then **Save settings**).

You can also ask in the words you saved, without `run`. A routine never runs this way unasked: Jump Master shows its name and steps and asks **Run it**, **Do as a task** or **Cancel** (Esc). The question also says when a step presses a checkbox, because that turns the setting off if it is already on, and that a routine gives no answer. Windows lists many switches as buttons, so when a step presses a button the question says once that this may turn something off. Enter means **Cancel**. If you add a few words ("export the weekly report for June") or leave a small one out, the question shows them. An exception or more to do ("export the weekly report but not the drafts", "open Reports and tell me the total") is an ordinary task, and so is anything else, and a request that fits two routines. In hands-free, on **Resume** and for an MCP client, only `run` and the name works.

In **Live**, say "run my weekly report". A card shows the routine's name, its app and every step. Nothing runs until you press **Allow once**: saying yes is not enough, and saying anything, a new request, **Stop** or Esc twice closes the card. The steps then run one by one with the usual checks and questions, and stop at the first control that does not match; the companion says which step and how many ran. They count as one act for **Undo**. The routine's app must be the shared one or, on the whole desktop, the one in front. If it is not, Live tells you which app to open and does not switch for you. The voice service gets the names of the routines you could run there (for the shared app, or on the whole desktop for every app you have not hidden), whether a routine ran, how many steps, why it stopped (for example that it types into a search box) and the app to open. It never gets the steps or saved words from the routine; it still sees the screen you share. Live cannot record a routine, change a word in one, or run one in Guide or a dry run. On the whole desktop Live does not start a routine that types into a search box: choose its app from the app list and start Live again. There, a taskbar button with exactly the name of a missing control could be pressed instead; share the one app to rule that out.

A word that a routine types into a search box can change from one time to the next. The save dialog says which one ("Ana can change each time"), and "search for Ben in customers" then offers the routine you saved as "search for Ana in customers". The limits: one word per blank, letters only, nothing private or risky and no word like "all" or "another"; the word you saved stands only once in the task; one app; Background or a dry run; and only an empty search box whose name starts with "Search" (or "Type here to search"). An address bar, a box in a dialog, a box that also does something else ("Search or start a new chat") and one with a private or risky word in its name offer no routine. If the box still holds text when the routine runs, it stops there. **Pressing Enter is not saved yet:** a task that pressed Enter to search offers no routine. It works where the results appear as you type, or with a button to press such as **Find**.

## Local MCP client

A coding agent or another program on this PC that speaks MCP can ask Jump Master for tasks in one app. It is off until you turn on **Allow a local MCP client** in Settings. Add the command shown there to your MCP client (it starts `bridge.py --mcp` from Jump Master's runtime folder). Then choose the app and mode, and click **Connect MCP client** in the companion. You approve that app and mode once, and the companion shows `MCP connected · <app>` while it lasts.

The client has three tools: the status (app, mode and the last result, as text), run a task, and stop that task. Each task it asks for waits for your approval in Jump Master, like a task you typed, and the approval says an MCP client asked. Steps that need a separate approval are asked in Jump Master too; Guide and Dry run never click or type. The client cannot approve anything, change settings, read your keys, pick another app or mode, or see the screen; results are the outcome, the reply and any problem, with key-like text removed.

Jump Master listens only on this PC (127.0.0.1), with a new random key each time you connect, kept in `%LOCALAPPDATA%\FreefallPC\mcp-endpoint.json` while connected. Disconnect, Stop, Esc twice, hiding the companion, opening the main window, another app or mode, locking or suspending the PC, closing Jump Master or turning the setting off disconnects it and removes the key. A program that sends a wrong key 5 times disconnects it too.

## Due this week

Jump Master can list what is due in the next seven days, read from the calendar link of Canvas. In Canvas, open **Calendar**, choose **Calendar Feed** and copy the link. In Jump Master, open **Workspace, Today, Due this week**, paste the link and press **Show what is due**. After that, `what is due this week` typed on the home screen opens the list too. No model and no key are needed.

- Each item says its day, its time and its course. An item with no time is due that day: Canvas sends work due at 11:59 pm without a time. Times are in your PC's time zone. **Open** shows the item in your browser.
- With a link saved, the home screen has one line, such as "3 due this week. Next: Problem set 4, tomorrow", in place of the second example. When some items could not be read, it says so. With nothing due in the seven days, the line and the list name the next deadline after them, up to a year ahead.
- The course site decides what its calendar holds. Work without a due date is not in it, and the list does not know what you have handed in. What the calendar does not call an assignment or due is shown as an event.
- Events that repeat weekly are followed. Of any other repeating event only the first date can show, and the list says so.
- The calendar is read when the list opens and every 30 minutes while Jump Master runs. If a read fails, the list says why and when it was last read. It is not kept when Jump Master closes.
- Anyone with the link can read your calendar. It is encrypted on this PC with your keys and is sent to no one but its own site. Nothing on the list goes to a model: its window is left out of screen captures and closes when a task or Live shares a whole screen. **Remove link** deletes the link and the list. The link itself goes on working until the site gives you a new one.
- The https link of another calendar, such as the secret iCal address in Google Calendar, works too. Times are read with the time zones the calendar describes. A time in a zone that neither it nor your PC describes is shown as written and marked **time zone not known**.
- A link to an address inside a private network is not read, and neither is one that only works through a proxy.

## What needs an answer

With Outlook, Thunderbird or the browser your mail is open in chosen as the app and your inbox in view, type `what needs an answer`, `which emails need a reply`, `what did I miss in my mail` or a question like them that names your mail or inbox. Jump Master reads the mail list on the screen and shows the messages that seem to ask you for an answer, most pressing first, each in the words of the list.

- It only reads. No mail is opened, marked, moved or sent. Only what the list itself shows is read: usually the sender, the subject and the first words. Older mails and the rest of a long mail are not, and the window says how many messages were read. When the screen does not look like a mail list (an open mail, a calendar, contacts), nothing is sent and Jump Master says so.
- It is made for an inbox in English. In another language, or at a Gmail label of your own, it usually finds no mail list. When the list does not show clearly who sent a mail, no sender is named.
- The words of the list go to the model service you chose, once, without a picture. You are asked before the first time. Some keys and passwords are recognised and taken out first, but a password in a sentence, a PIN or a one-time code is not, and it is sent with the other words of the list. **Local commands** cannot do this.
- The model only chooses the messages. It can miss one or choose wrongly, so check the mail itself. The list is not saved. It is gone when you close its window, and it closes when a task or Live shares a whole screen.

## A table from the screen

Choose the app that shows the list, not the whole screen, and type what you want: `put these hotels in a spreadsheet with name, price and rating`, `make a table of the invoices in this email`, `list the due dates on this page in a table`. It works like a Guide task: the model gets a picture and the words of that window, with the usual review before the first time, and nothing is pressed or changed. The table opens in a window of its own.

- **Copy table** puts it on the clipboard for Excel or Google Sheets. **Open in Excel** saves a new workbook in Documents\Jump Master and opens it. In the workbook plain numbers and prices in $, £ and € are numbers you can add up. Text that begins like a formula stays text.
- Every value is compared with the words the window gives. One that is not among them is marked **check**, also in what you copy or save: it was read from the picture alone, or made up. A crowded page does not give all its words, so good values can be marked too. A value without the mark stands somewhere in the window, but can still be in the wrong row, so look before you use it.
- Only what is on the screen is read, at most 60 rows and 8 columns at a time. For more, scroll or open the next page or another site, then choose **Add from the screen**: the new rows come below under the same columns, and a row that is there already is not added twice. Each time is one more request to the model. To read another app, choose it in the app list first.
- To change a sheet that is open already, share Excel or your browser and ask for the change as a task.
- The table is held by its window and is gone when you close it. **Local commands** cannot make one.

## Find a file

Type `find the PDF I downloaded yesterday`, `where did I save my lease` or `find the letter I wrote to Anna` on the home screen. A window lists the files that fit, the newest first. Open one, show it in its folder, or copy it and paste it into a mail.

- It works without a model or a key, and nothing leaves your PC. Nothing is changed.
- It looks in Downloads, Desktop, Documents, Pictures and Videos, by kind, day and the words in the name or in the folder's name. Words inside files are found through Windows Search, where that is on and has read the file.
- Up to 30 files are shown. Hidden files are left out. A program or a zip file is shown in its folder and not opened.
- If you meant something else, **Do it on screen instead** hands the same words to the model.
- Say where something is if you mean another place: `find the invoice in my mail` stays a task for the model.

## Sort files into folders

Type `sort my Downloads into folders`, `clean up my desktop` or `sort my photos by year` on the home screen. Jump Master shows every file and the folder it would go into. Nothing moves until you press **Move**, and **Undo** puts the files back. After you close that window, **Undo** stands on the home screen until your next task, and `put my files back` works until you quit Jump Master.

- It works without a model or a key, and nothing leaves your PC. Only names, sizes and dates are used, and for photos by year or month the day the photo was taken.
- It sorts by type, year or month, in Downloads, Desktop, Documents, Pictures, Screenshots or Videos. Leave out a group by clearing its box.
- Only the files directly in that folder are moved, each into a folder inside it. Folders, shortcuts, hidden files, unfinished downloads and types it does not know stay where they are. So do files that belong together, such as a photo and the edits saved beside it, or a program and its parts.
- Nothing is deleted or replaced. A file whose name is taken there gets a number, and one that is open or has changed since stays, with the reason.
- A folder that holds a code project is left alone, and so are the pictures beside a LaTeX, video or design file that may use them. A program that remembers where a file was, such as a list of recent documents, will not find it at the old place.

## Name files by what is in them

Type `rename the scans in my Downloads by what they are` or `give my screenshots better names` on the home screen. A window lists the PDFs, pictures and Word files in that folder, with the ones whose name says nothing first and already chosen, such as scan_0001.pdf or Document (3).docx. Press **Read**, check the new names, such as `2026-03-14 PG&E Electricity bill.pdf`, then press **Rename**. **Undo** gives the old names back, also after you close that window, as with sorting files.

- It needs a model. The first page of each PDF you choose, or the picture itself, goes to the model service named in the window, with everything it shows: amounts, addresses and numbers too. Of a Word file it is the first words, about a page; passwords and keys that are recognised are taken out of them. File names are not sent. Choose a model on your PC to keep the files here.
- Each file is one model request, at most 40 files at a time. They count toward your usage limit.
- The model can be wrong, so check the names. It is asked to leave out account, card and tax numbers, and Jump Master takes long numbers out of the name.
- Nothing is renamed before you press **Rename**, no file is replaced, and the contents and the ending of a file never change.
- Older Word files (.doc), files that are only in the cloud, files over 100 MB and a photo with its edits saved beside it are left out.

## Check what is on the screen against a file

Show an email, an essay or a booking in its app, choose that app, and type `check this email against the price list`, `does this essay follow the rubric` or `compare this page with my booking confirmation`. Jump Master asks which file you mean: a PDF, a Word file or a picture. Then it lists what does not agree: what it is, what the screen says, what the file says and on which page. For a file with requirements, such as an assignment, it also lists what the screen seems to miss. Nothing is pressed, typed or changed.

- It needs a model that takes several pictures at once; a small one on your own PC may miss pages. The picture and the words of the window go to it, as with any task, and the first 8 pages of the file with everything on them. Of a Word file it is the words, up to about 20 pages; passwords and keys that are recognised are taken out of them. The name of the file is not sent, unless you type it. It is one model request, but one with more pictures than usual, so it costs more than most.
- Only what is on the screen is compared. For a long text, scroll and ask again.
- The model can miss a difference or see one that is none. A value of the screen that is not in the words the window gives is marked "check". Values from the file are not marked, so look at the page it names.
- Older Word files (.doc) and TIFF scans are not read. Save them as a PDF first. Pictures, symbols, hidden text, headers, footnotes, comments and the numbers Word gives to lists and clauses are left out of a Word file.

## Fill in a form from a file

Show the form in its app, choose that app, and type `fill in this form from my CV` or `complete this application with the details from my passport`. Jump Master asks which file you mean: a PDF, a Word file or a picture. The first 8 pages or the words of the file go to your model once, with a picture of the window. You then see each field with the value the file gives. Correct a value or untick it, then press **Fill in**.

- Nothing is typed before you press it. Then an ordinary Background task types exactly the values you left ticked, in the same app and with the same permissions as any other task. It is told not to press a button that sends, saves, pays or goes to the next page. It asks you before boxes to tick and some other fields, one by one. The list stays open, to compare with the form or to try again.
- Passwords, codes, card and account numbers, signatures and boxes that agree to something are left for you, and named. So are fields the file does not answer.
- A value that a Word file does not have in these words is marked **Check**. Pages of a PDF or a picture are read as pictures, so there nothing can be compared: look at the values yourself.
- The values go to the app the form was read from. In a browser, keep the same tab in front.
- Only the fields on the screen are read. For a long form, scroll and ask again.
- The values are part of the task, so they stand in your activity like the words of any other task.

## Put what is on the screen in your calendar

Show a flight, a hotel booking, an email or a syllabus in its app, choose that app, and type `add this flight to my calendar` or `put these deadlines in my calendar`. Jump Master lists the dates it found, with the time where each thing happens and, when that differs, the time on your PC. **Google Calendar** opens one of them in your browser as a new event, filled in; you save it there. **Open in calendar app** saves the ticked ones as one calendar file in `Documents\Jump Master` and opens it in Outlook or whatever opens such files. **Import into Google Calendar** saves the same file and opens the page where Google Calendar imports it: choose the file there.

To work with a file, drop it on the window: a PDF, a Word file or a picture. Choose what it becomes: slides, a study guide, a summary, a table in Excel, dates in your calendar, or the answers for a form on the screen. Nothing is read or sent before you choose. When Jump Master runs as administrator, Windows does not let you drop files on it, so type the words instead.

For the table in a file, type `put the table in this PDF into Excel` or `make a spreadsheet from bank-statement.pdf` and choose the file: a PDF, a picture or a Word file. When the file prints a total, Jump Master adds up the rows and says whether they agree. **Open in Excel** saves a new workbook, and **Copy table** is for a sheet you have. At most the first 20 pages are read, and a very long table can end early; the window says so.

For dates in a file, type `add the deadlines in this PDF to my calendar` or `add the dates from syllabus.pdf to my calendar` and choose the file: a PDF, a picture or a Word file. No app has to be open. Dates in the past come unticked, and at most 60 fit at a time.

- Jump Master adds nothing to a calendar itself, and it doesn't look for a date that is in your calendar already.
- It needs a model. The picture and the words of the window go to it, as with any task, in one model request. Google gets a date only when you press its button.
- Of a file, the first 20 pages go to your model as pictures, or the words of a Word file without the keys and passwords that are recognised. A PDF gives no words to look dates up in: there "Check" means that the weekday, the day or the time the model copied doesn't fit its date.
- Each day and time is looked up in the words of the window. It says "Check" when one isn't there or doesn't match, when 03/04 can be read two ways, when a date without a year is more than half a year away, when the window doesn't say where it is or names another US or Central European time zone, or when the clocks change in that hour. Months are read in English, Spanish, French, German, Italian, Portuguese and Dutch, weekdays in English.
- An app such as Outlook may open a file with several dates as a calendar of its own. To add them to yours, import the file there.
- Compare every date with the screen all the same. A model can miss one or get it wrong.

## Put receipts in a spreadsheet

Type `make a spreadsheet from the receipts in my Downloads`, `make an expense report from my receipts` or `add up the invoices on my desktop`. A window lists the PDFs, pictures and Word files in that folder and chooses the ones whose name says receipt, invoice or bill; tick others yourself. Press **Read**, compare each amount with its receipt, clear the ones you don't want, then press **Make a spreadsheet**. It opens in your spreadsheet app and is saved in Documents, in the Jump Master folder.

- It has a row for each receipt, with the day, who was paid, what for, the amount, the currency and the file. Below them is a total for each currency, as a formula, so it stays right when you correct an amount. Currencies are never converted.
- What is sent and what it costs are the same as for naming files. No file is changed. Of a Word file about the first four pages go along. Older Word files (.doc), files that are only in the cloud and files over 100 MB are left out. At most 40 files fit at a time, the likely ones first.
- The model can misread an amount. One it cannot read is left empty, and the window says how many are not in the total. It also says when two receipts have the same day and amount.
- Only the first page of a PDF is read. A total on a later page is missed, so check long invoices.

## Make slides from a file

Type `make slides from this PDF`, `turn my essay into an 8 slide presentation` or `make slides about photosynthesis for 6th grade`. For the first two, choose the file: a PDF, a picture or a Word file. A window lists the slides. Correct them, untick the ones you don't want, then press **Make**. A new PowerPoint file is saved in `Documents\Jump Master` and opens. What the speaker can say is in the notes under each slide.

- The first 20 pages of a PDF, or the first 60,000 characters of a Word file, go to your AI service. Nothing on the screen does.
- A model can leave out what matters or get it wrong, so compare the slides with the file. For a Word file, figures the file does not have are marked "Check".
- Slides about a subject come from what the model knows, without a source.
- For a Word document, type `make a study guide from this PDF`, `make a quiz from Chapter 3.pdf` or `write a cover letter from my CV`. The window lists its parts, and **Make Word file** saves it with Word's own headings and lists. What the file does not say is left in square brackets, such as [name of the company]. With Word or a notes app chosen, `from my notes` is a task for that app, so name the file instead. `In Google Forms` and other apps' names also make it a task.
- There are no pictures on the slides. Google Slides can open the file from Drive.

## Be walked through something, one step at a time

Choose the app, or the whole screen when it takes more than one, and type `walk me through turning on dark mode` or `show me step by step how to merge cells`. Jump Master says one thing to do and marks where. You do it. When you click the marked control, it looks at the app again and shows the next step, until the screen shows that you are there.

- You do every step. Jump Master never clicks or types in a walkthrough.
- When a step is to type, drag, right-click or choose something, or when nothing is marked, press **Next step** once you have done it, or type `next`.
- Lost? Type it, such as `I don't see it`. Until the walkthrough ends, everything you type is part of it, and Jump Master stays in Guide, where it can't act. **End** or `stop` ends it, and your own mode comes back. So does stopping a step with Esc twice, choosing another app or mode, or 20 minutes without a step.
- It needs a model, and each step is a new picture and one task of its own on your usage. After 30 steps it stops; ask again to go on.
- While a marked step waits, Jump Master checks whether the mouse button goes down on the marked control. It doesn't keep or send where you click.
- With **Show where Jump Master points, on the primary screen** off in Settings, the steps come as text only and you press **Next step** each time.
- A step that asks for a password or a code is not shown. Do that one yourself, then press **Next step**.
- A model can point at the wrong thing. Before a step that buys, sends or deletes something, read what the app says.

## Marks and pinned answers

- In Guide, with pointers on in Settings, a vision model can circle a control, draw a box around an area or number the steps on the app you shared. Marks sit over that app only, follow it when it moves or its display scaling changes, hide while another app is in front and go when it changes size or closes. They never take a click: the app underneath works as usual. Jump Master hides them over a password field.
- Dismiss one mark from the list beside the activity, or press Esc, say "clear drawings" or click **Clear marks** to remove them all. Stop, a scope change and closing Jump Master remove them too.
- Click **Pin answer** to keep the last answer as a card beside the shared app. Pin several to compare them. Drag a card to move it and use its close button or **Close all** to remove it. Cards hide while the app is minimized or behind another app and while Windows is locked. A scope change, the plus button and closing Jump Master remove them. Settings has larger text and higher contrast for cards.
- Marks and cards stay in memory, are left out of every screen capture and never reach the model.

## Hidden apps and password fields

The draft check is optional and off by default. Turn it on in Settings, **Request privacy**, **Check drafts for passwords before sending**. While it is off, Jump Master does not look at your drafts for passwords or keys and never holds back a request, an answer, a correction or a Live session because of one.

When it is on, press **Ctrl + Shift + H** in an idle task field for a local text preview. Jump Master masks likely credentials and email addresses. **Replace draft** only edits the field. Check the result before submitting it. Likely credentials also hold back model requests, typed Live messages, answers and corrections. Only the draft that was flagged is held back: a blocked correction does not stop an existing task, and a Live session always starts. With the check on, the same section can also limit desktop tasks to Local commands and the offline demo. This limits desktop task dispatch only. It does not disable other network features such as Workspace services. Pattern matching can miss secrets. It cannot sanitize images, speech or arbitrary content inside another app.

Jump Master masks password fields that apps identify to Windows. If it can’t verify their locations, screen sharing pauses. After two seconds, look for **The screen is paused** in the activity list. Sharing can resume when Jump Master can verify the fields again.

Jump Master cannot recognise a password, a code or an account number anywhere else. For apps that show those, use Settings, **Apps and websites Jump Master never shares**: one program name per line. It starts with common password managers and authenticators, which you can edit. When you share the whole desktop or a display, the windows of those apps are blacked out in every image (the taskbar and desktop are never treated as one of them). None of them can be chosen as the one shared app; the app list marks them "never shared". The review before each task says what is hidden. The names stay on this PC and are never sent to the model.

In the same place you can list websites, such as your bank, one address per line. The list starts empty. While a browser window on the shared screen has one of them open, or any page of it, Jump Master sends no picture and no text and does nothing, and the activity list says which website paused it. It goes on a second after you leave the website; a task that waits 30 seconds for that stops. If a browser doesn't say which website a window has open, Jump Master pauses as well. Vivaldi never says, so with a list Jump Master waits while a Vivaldi window shows. The same goes for a crashed tab, for developer tools or an extension in a window of their own, and for a video in a window of its own. An empty window that a website fills by itself (its address is about:blank) counts as no website, so close such a window of your bank yourself. This works in Edge, Chrome, Firefox and other known browsers, in reader views too; an app that shows web pages inside its own window is an app, so list its program name instead. Four things it doesn't do: a website that another page shows inside itself is not noticed, the title of a tab or window can still be seen on the taskbar or in the row of tabs, so can the small pictures Windows shows there and when you switch windows with Alt+Tab, and desks don't use the list, because they have a browser of their own where you aren't signed in. The model is told the address of the website that paused it, not what is on it.

When you share one app, Jump Master binds that exact process, by its process ID, not by name. For File Explorer that means its own windows only: never the taskbar or the desktop.

## More than one display

When you share one app and move its window to another display, the next image comes from that display, at that display's scale. A step planned before the move is refused, never clicked at the old position. If the window sits across two displays, images pause with "the shared app is split across displays" until you move it onto one. Whole desktop shares the display with the window in front, whichever display that is.

To share a whole other display, pick it in the app list: with more than one display the list names each one with its number and resolution ("Display 2 · 2560 × 1440", in pixels as Windows Settings shows them), after Whole desktop. A display is shared like the whole desktop, in every mode; local commands need one app. The review before the task and the status line name the display, and nothing on your other displays is shared. Password fields and the apps on your hidden list are blacked out on it as on the whole desktop. If the displays change between your choice and the start, the task does not start: choose the display again. If the display is unplugged during the task, sharing stops and the task ends; Jump Master never switches to another display.

The app list names each app as the app names itself ("Microsoft Word") and, with more than one display, says which display it is on. When two open apps have the same name, the list adds the window's title ("Microsoft Word · Letter - Word · display 2"), and the process number if the titles match too. Point at an app to see its program name and number; notes and hidden apps use the program name. An app that does not give its name is listed by its program name. The title is only shown in the list: the task is still bound to the process you picked, and titles are never sent to the model or written to a log.

Drag the companion to the top-left, top-centre or top-right of any display to dock it there. Until you drag it, it docks on the display of the app you share. If its display is unplugged it moves to the primary display, and it docks again when the layout or scaling changes.

Guide pointers, marks and pinned answers appear on whichever display shows the shared app or the shared display, also at a negative position or at a different scaling from the primary display (for example 100% and 150%). Jump Master reads each display's position and scaling from Windows as it places them, so they follow a display change too.

## Teach a playbook across apps

In **Local commands**, choose Background. On the main window open **Playbooks → New playbook → Teach**. Choose a disposable app, say or type “Click” and an exact button name, then repeat with another app. The visible teaching counter includes only named presses Windows acknowledged. Jump Master does not record general mouse or keyboard activity. The actions you demonstrate are real.

Choose **Stop teaching** to inspect, remove or discard steps. Give the sequence a name to save it in your Windows-encrypted settings. This retains app names, instance numbers, control labels and roles. Labels may be sensitive. Keep up to 20 playbooks of 12 steps each. Hiding the main window ends teaching. Assign a different running process to each numbered instance. Pausing ends replay. Check what ran before restarting.

Choose a saved sequence and check each target instance. **Rehearse** looks up the controls in Guide without pressing them. It cannot reveal controls that require an earlier click. **Run steps** uses Background and checks each label and role again. A missing, duplicate or changed match stops the sequence. **Stop playbook** prevents further steps. Previous actions are not undone. Check the result in each app.

## Save a screenshot

Choose a real app in Background or a display in Drive. Type **“Take a screenshot.”** Jump Master saves one JPEG of the shared view in **Pictures\Jump Master**. The image uses Jump Master's capture resolution and privacy masks. A selected app stays isolated. Your Pictures folder may sync to the cloud.

The request expires after ten seconds without a usable frame. The offline demo, Guide and Dry run do not take this shortcut, and neither does Live: those send the words on as an ordinary request.

## Local commands

If you select offline Parakeet speech, Jump Master starts checking and loading the installed model in the background at startup and after you save settings. This uses memory before the first request. It does not open the microphone or download files. The helper exits after about ten idle minutes. Opening the companion can start it again.

In Settings, **Look up controls locally in Guide** lets you keep a model selected while routing named control lookups to Local commands. Choose one app and try “show me Add star”, “point to Save” or “list controls”. A miss stays local. Other requests, other modes and other scopes still use your selected service. Local lookups are excluded from the model's recent conversation.

While Local commands is selected, Jump Master keeps one worker ready for the next request. It uses memory while waiting. It starts no screen capture, client or microphone until a request arrives. Each worker handles one task and exits. The normal sharing and review prompts still apply.

Choose one app and press **Ctrl + L** in the empty task box to switch to Guide and list controls. You can also type **list controls** or **find controls save** to search for names containing “save”. The desktop and expanded companion show five results at a time. **Next** and **Previous** browse up to 50 results locally, without another screen read. Guide points to the first five. Changing pages clears those marks and the number shortcuts follow the visible page. Searching never clicks, even in Background or Drive.

If you ask for “the Add star button” or mistype “Add tsar”, Jump Master can suggest **Add star**. A close match never clicks or points on its own, even in Drive.

Choose a name to draft a “Show me” request. For an immediate lookup, choose **Point** or press **Ctrl + 1** through **Ctrl + 5** in the empty task box. Jump Master switches to Guide and finds the control again without clicking. If Guide finds a single eligible control, **Review step** lets you approve one action in Background from the main window or expanded companion.

You can also say “show me number two” or “point to the first one” with Local commands. Jump Master looks up that label again in Guide. A spoken number cannot approve a click.

Search results clear after one minute, on the next task or when you switch apps. The list uses accessibility names, which can include private text. It skips unnamed and ambiguous controls and never reads a field value for the list.

Choose Local commands, save, and pick one running app. This mode requires no model, key or network. It uses the app’s accessibility labels and Jump Master’s built-in command grammar. Try “show me Cancel”, “where is Name” or “scroll down” in Dry run first. To activate a named button, select Background and request “click OK” in a disposable test window. Only approve if that is the action you want. Ambiguous or unsupported named controls are refused. Windows applications differ in how they expose controls and accept background actions. For general language requests use a vision model.

### Sort and chart a copy in Excel

Select one range in desktop Excel with two headers, text labels on the left, and numbers on the right. Use 2 to 1,000 rows of data. Hidden rows or columns, merged cells, formulas and formula-like labels are refused.

Choose Excel in **Local commands** and switch to Background or Drive. Type **“Sort this spreadsheet and create a chart.”** Review the scope and choose **Create copy**. Jump Master reads the selected range locally, including rows outside the viewport. It creates a new unsaved workbook with the rows sorted largest first and a linked column chart. The source stays unchanged. Save the copy yourself if you want to keep it.

### Practice on a real Windows control

The practice window is **JumpMasterPractice.exe**, which comes with the installer and the portable ZIP.

In the offline demo, or with Local commands, leave the draft empty and choose **Open practice window**. In the demo, confirm to save Local commands and Guide as your defaults. You can change them in Settings. Jump Master selects the sample process and fills in the first request. You still choose when to run it. Keep the sample visible beside Jump Master.

| Try this in Jump Master | What to look for |
|---|---|
| Guide · **Show me Add star** | Approve local sharing. A pointer identifies the button and the count stays at zero. |
| Background · **Click Add star** | Review the request. After approval the count increases by one. |
| Background · **Click Send** | Decline the extra review. No receipt appears. Repeat and approve once to see a practice receipt. |

![The sample window with a star counter, Add star, Send and Reset buttons](screenshots/practice.png)

These requests use the normal Windows capture and control path. The sample has no account or messaging code. **Send** changes only its receipt label. **Reset** clears the counts. Closing the window discards the session. To switch to a personal app later, select it explicitly and start again in Guide.

## Hands-free requests

Open the companion, select one app, choose Guide or Dry run and click **Hands-free**. Review the provider and sharing details. Say “Jump Master, show me Name” and wait for the reply before the next request. Background requires an extra review for each task. A session has no time limit. **Mute** closes speech input and leaves typing available. **End** stops the task and microphone. Hiding the companion, leaving it for the dashboard, losing the target, locking the PC or a failed session ends listening. Starting again requires a new opt-in.

Windows English speech recognition runs locally. The provider gets accepted requests and the selected app’s screen and controls. Hosting charges can apply. No microphone audio goes to the provider. While speaking, a stable named-control request can show a local accessibility preview. Only a final request can start a worker. Playback on the default output suppresses new spoken requests. “Jump Master stop” and “Jump Master mute” remain available. “Jump Master cancel” and “Jump Master never mind” also end the session. The old wake word, “Freefall”, no longer starts anything. While a task runs, “stop” on its own stops it as soon as it is heard, before you finish speaking. A spoken “yes” or “allow” never approves anything: approvals take a click or a key in Jump Master’s own window. The dot in the companion takes the signal colour only while the microphone is open or a task runs. Anyone within earshot can use the wake phrase. Use push-to-talk around other voices or audio playing on another device.

## Drive

**Drive** is the fourth mode. It moves your real mouse pointer and types with your real keyboard, on the whole desktop or in the one app you chose. A marker shows where the next click goes. The review window for a step that needs your approval does not take the focus from the app being driven. On the whole desktop an approved step goes only to the app that was in front when you were asked: if you switched to another, it is not sent, and Jump Master says so. Sending, deleting, paying and entering a password still ask every time. Esc twice or Stop ends it. Use Drive for apps that Background cannot reach.

## Live voice

To ask about a chart or a status light, open **Settings**, choose **Gemini Live** under **Live voice** and turn on **Follow visual changes**. The setting is off by default. Choose what to share, start Live and review the sharing prompt.

Try “What changed in that chart?” When the shared area changes, Jump Master can send Gemini a picture up to once a second, even when you’re quiet. It can pick up smaller color changes on high-resolution displays, but brief changes can still be missed. Extra pictures can increase costs and slow replies.

With OpenAI Realtime, choose **Let OpenAI judge when I finish speaking** in Settings, **Live voice timing** (under More settings), to use [semantic turn detection](https://developers.openai.com/api/docs/guides/realtime-vad/) with low eagerness. The provider estimates when your sentence is complete. It can still interrupt or wait too long. This optional setting replaces the fixed pause for OpenAI only. Turn it off to resume your saved pause. Audio still goes to OpenAI.

With Gemini Live, the default, your microphone is sent while someone speaks and for ten seconds after. Then the sound stays on this PC until the next voice, and the second before that voice goes along, so the first word is whole. Google charges a paid key for silence as well, and again with each later answer. A loud or changing noise, such as a TV, counts as a voice and is sent. A whisper far from the microphone can be missed: come closer or say it again. Once a minute one silent chunk made by Jump Master keeps the connection open. Your screen is still shared while it is quiet. The other Live services get the microphone all the time.

**Mute** closes the microphone and clears audio still waiting in the app and worker when each receives the mute command. Audio already forwarded cannot be recalled. Screen sharing and typed requests continue. Choose **Stop** to end the session.

Starting **Live** uses your Live voice service even when **Local commands** is selected. It shares microphone audio and the chosen screen or app with that service, and the sharing notice names that service before the microphone starts. Local commands without Live stay offline.

Live voice is a spoken conversation with a realtime model that hears your microphone, watches what you share, acts while you talk and can answer aloud. Set it up in Settings, **Live voice**: choose the service (Gemini live, Gemini full duplex or OpenAI realtime) and a key, or leave the key empty to use your saved Gemini or OpenAI key. **Speak replies** plays its answers. The timing settings are in **Live voice timing**, under More settings. **Headphones: talk over the reply** keeps the microphone open while it speaks; with speakers the microphone is not sent while a reply plays. **Pause before acting** sets how long you can pause before the model answers: Quick (300 ms), Balanced (400 ms, the default) or Patient (1200 ms). A longer pause lets you stop mid-sentence without Live acting on half a request. If you start talking again before Live has acted, it waits until you stop and then acts once on everything you said, and an action that comes within 0.7 seconds of your last word (0.6 at Quick) first waits for that much quiet. With Gemini Live, Balanced acts at a median 0.91 seconds after a short request, against 0.98 at the old 700 ms, and a 0.6-second pause in the middle of a sentence stays one request in 12 of 12 tries ([method](../docs/benchmarks.md)). Patient adds about half a second. Gemini full duplex decides turns itself and ignores it.

Click **Live** on the home screen or in the companion, or press the talk shortcut once a Live key is set. It uses the mode and scope you chose, like a task. The first time for each service and kind of scope, Jump Master says what is shared and with whom, and remembers your answer. You can speak at once: the companion says **Listening** as soon as the microphone is open, and what you say while the session connects is kept on this PC and sent first when it is up (the last 15 seconds). With a Live key saved, Jump Master keeps the next worker loaded so Live starts sooner; it shares nothing and holds no microphone until you start Live. A session ends by itself after 10 minutes in which nothing is said, typed or done, so that a forgotten one does not go on sharing your screen or cost money. A minute before, it asks whether you are still there. When you asked it to watch for something, it goes on for up to an hour without you. **Mute** stops sending your voice; **Stop** or Esc twice ends the session. Live voice is the only feature that sends your voice to a model.

## Desks

Choose a model, then type what you want looked up on the home screen, such as “hotel in Lisbon 12 to 15 February under $200 a night”. Press Enter, read what is shared and choose **Search the web**. The results come back as one table. To set up a search yourself, open **Desks** from the home screen or tray. Write one question, list the items to research on separate lines and name the fields you want in the table. Each desk runs in its own signed-out copy of Microsoft Edge while you keep using your PC. Press **Esc** twice within a second to stop all desks.

Press an address in the Source column to open that page in your own browser. The link shows the site it goes to.

After the searches finish, select **Show only results to review** to see failed searches and answers with missing or unmatched values. A reported gain of 12% needs review if the source shows −12%. Check the context even when a number matches.

Copy the table or save it as a workbook or slides. These include every row, even when the filter is on. The [Desks guide](DESKS.md) explains what each browser shares.

## Full access

Settings, **Full access**, gathers what Jump Master can be allowed to use in one place. **Turn everything on** turns on all of it and reports each step. To turn them on one by one, press More settings and use **Full access, one at a time**: **Run as administrator** without a Windows prompt at every start (a task in the task scheduler starts Jump Master for your account), Windows permission prompts shown where Jump Master can see them (it still asks you first), the microphone for desktop apps, keeping the PC awake while a task runs, and starting with Windows in the tray. Without Run as administrator, Windows ignores clicks and typing from Jump Master in apps that run as administrator, and Esc twice is not heard there.

## Pause and resume

Click **Pause** during Background, or click, scroll or type directly in the target app. The worker exits, dropping queued input and stopping screen sharing. **Resume** requests fresh approval and starts again with the same process identity, current screen and recent acknowledged steps. Review any changes that happened before the pause. A model can still repeat a step. **Stop** discards the paused request. Already completed changes stay in place. If the app was closed or replaced (opened again, even with the same name) while paused, Resume does not continue in it: Jump Master says so and asks you to choose the app again, then shows the usual approval, which says the earlier steps may not show in the new one.

## Change a running task

While a task runs in Background or Dry run, type in the companion and press Enter to change the steps still to come, such as "put the legend on the right instead". In a hands-free session, say "Jump Master" and the change. Jump Master holds the next step at once, says "Changing the task", and continues from the current screen with your task and the change together. Steps that already ran stay done and are not repeated. A step that went out but was not confirmed is checked on screen, and if it would run again you review it first. Steps the old plan had not run are dropped; a late reply from the old plan is ignored. Afterwards the activity list says what was kept, checked and dropped. A change cannot pick another app or mode, share more, or approve anything: for that, stop and start a new task. Up to 5 changes per task.

## Action pace

Settings, **Action pace**, sets how fast Jump Master's own clicks and typing go out in Background. **Normal** is the usual speed. **Slow, to learn by watching** waits about a second before each click, key and typed line, and types one character at a time (a long line goes out a few characters at a time, so no step takes more than about 8 seconds longer). The model, the model service and every check stay the same: Jump Master still checks the app right before each step, and Stop, Esc twice or your own click in the app stops a slow step at once. There is no faster setting: Normal already sends each step without waiting, and the waits that remain are for the app to respond.

A single click that names a control of the app you shared, such as "click Save" or "press the Export button", runs at once without asking the model, so it is quicker and costs nothing. The safety check still asks before a button such as Send, Delete or Pay. If the control cannot be used, the model does the request instead.

## Opening apps, folders and links

In Background, Jump Master can open an app, a folder or a web link when your request names it, such as "Open Notepad and type hello" or "Open the Downloads folder". When the app you shared has a control by that name, such as "open the Layout tab" in Word, Jump Master uses that control instead. Say "folder" or "app" when you mean one. The sharing review lists what it may open, and it opens nothing else. Anything else the model tries to open is refused, unless the safety check asked you about that one step and you chose to allow it once.

Jump Master opens only an app the Start menu lists, by its name; a folder on this PC, such as Downloads, Documents or a full path like C:\Users\you\Reports; or an https link, in your default browser. It never opens a command prompt, PowerShell, a script, an installer, a program from a temporary or Downloads folder, a network path or any other kind of link, and it never adds options to what it opens. Opening an app does not share it: Jump Master still sees and acts only in the app you shared. Guide and Dry run open nothing.

## Controls

- Ctrl + Enter runs your request. Press Stop, use the tray menu, or press Esc twice within a second during a real task, in any app or in Jump Master's own windows. One Esc in a text box that holds text closes nothing and clears nothing: press Esc again to close. Esc twice is not heard while an elevated window has focus. Use Stop in that case.
- Hold the shortcut shown by the mic (Ctrl + Alt + Space, with V or F as fallback keys) or hold the dashboard mic button to dictate using the installed Windows desktop speech recognizer. Release, check the text, then run it. Windows needs a supported speech language and microphone access. Change the shortcut, enable local spoken replies, or opt into sign-in launch in Settings.
- Minimize hides the window in the tray. Double-click the tray icon to reopen. Close the main window or choose Exit to quit.
- Settings and keys are encrypted with Windows user data protection in %LOCALAPPDATA%\FreefallPC\settings.dat. To forget a provider key, clear it and save. To reset all settings, turn off sign-in launch, exit, and remove that file, and settings.dat.previous if it is there. The installer leaves preferences in place. Each task starts a new session and the activity feed is held in memory.

## Updates

Settings, Updates shows the version you have. Jump Master checks for a newer version once a day, and when you press Check for updates. There is no switch for the daily check. It reads only this project's releases on GitHub (github.com/nadkilani/jump-master).

This build trusts no update key, so a check says "Updates are not set up in this build", sends nothing and offers nothing. Get new versions from the releases page until a signed release says otherwise.

What a check sends, exactly: one HTTPS GET to api.github.com for `/repos/nadkilani/jump-master/releases?per_page=20` with three headers, `Host`, `Accept` and `User-Agent: Freefall-update-check`. No cookies, no sign-in, no body, no identifier, no settings and not your version. If a newer release is listed, two more GETs with the same headers fetch its manifest and signature from github.com, which redirects to GitHub's download host. GitHub sees your IP address and the secure connection names the host, as with any web request. Nothing else is sent and nothing is stored except the time of the last check in %LOCALAPPDATA%\FreefallPC\update-check.txt.

An update is offered only when its manifest is signed by the key built into Jump Master, its version is newer than yours (never the same, never older) and its installer is no larger than 1 GiB. Nothing downloads until you press Install with the version on it. The installer is kept only when its size and SHA-256 match the signed manifest, in %LOCALAPPDATA%\FreefallPC\updates. Jump Master checks it again, holds it so it cannot change, opens Windows Installer with its own window, and closes so the installer can replace it. Start Jump Master again from the Start menu when the installer is done. Settings stay in place.

## Offline speech

Windows speech is the default and needs no download. For dictation that does not depend on an installed Windows speech language, open Settings, Speech to text, choose Parakeet v3, and press the download button. The button shows the size (639 MB) and the host (huggingface.co). Jump Master downloads 4 files of the English Parakeet v3 model, pinned to one revision, into %LOCALAPPDATA%\FreefallPC\models. Each file is checked against a SHA-256 digest written in Jump Master's source, when it is saved and again before every load. A file that does not match is deleted, and Settings says so. Transcription runs on this PC with no network connection; your recording is held in memory only. Delete model removes the files. Offline speech needs the Microsoft Visual C++ Redistributable (x64); if it is missing, Settings says so before anything is downloaded.

## Usage and the usage limit

Jump Master says about what your tasks cost, in USD: the session, and the latest task when there was more than one. It knows the standard paid prices of the models it suggests (OpenAI, Claude, Gemini and DeepSeek with your own key), as each service's page gave them on December 23, 2026, and the higher Gemini Flash prices from January 1, 2027. The estimate uses the service's own counts, with thinking and cached tokens at their prices when the service reports them. It leaves out separate step checks and requests without counts, and it does not know free quotas, discounts or taxes, so it is not a bill: check the service's dashboard for actual charges. For any other model the line says "price not known", and a spend limit says that it counts nothing. Live has an estimate of its own.

Once a session has usage, the home screen and the companion show it on one line: the model, the model requests Jump Master sent, the tokens by the model service's own count, the screenshots sent to the model, the time listening and the time in use (a task running or the microphone open). A count the service did not report is "not known", never 0; when only some requests reported tokens, the line says for how many. Hands-free requests and dictation send no audio, so they add no audio usage. With a separate decision model (Settings, Speed and step checks) its requests are not counted, and the line says "step checks not counted". The counts stay in memory, hold no text and start again when you clear the activity or come back from Settings.

Settings, **Usage limit**, takes a number of model requests, a number of minutes in use and an estimated spend per session. The first two work without any price; the spend is known when a request has ended, so the request that reaches the limit is the last one sent. Near the limit the line says when Jump Master will pause. At the limit Jump Master stops before the next model request, drops steps that have not run, mutes the hands-free microphone and refuses new tasks. Your task goes back into the task field. **Allow 20 more requests** (or minutes) raises the limit once and runs the task again after its usual review; **Stop** discards it. A model reply or a spoken phrase cannot lift the pause, and Jump Master never reopens the microphone itself: press Unmute when you want it.

## Find a moment in a video

With the Windows Media Player app chosen as the app, the home screen offers **Find a moment in this video** (the tray menu offers it for any app). Describe what to find, such as "the settings dialog", and optionally a time range like 1:30 to 4:00. The search runs in Background with the usual review: Jump Master pauses the video, clicks its timeline up to 18 times and asks the model about up to 16 frames, one at a time. That can be more screenshots than a usual task, and the review says so. No frame is saved. It leaves the video paused at the earliest match with the time and a short reason, or puts it back where it was (and playing, if it was) and says it found no reliable match. **Back to** and **Go to** move the video again, each after its own review. Stop and the usage limit end the search at once and leave the video where it is; the row then offers to move it back. A moment shorter than about a twelfth of the range can be missed: choose a narrower range for short moments. The player must show its position and length as text beside its timeline.

## Turn that on, after Guide points

After Guide points at a checkbox, switch, option or button in one app, the home screen says what it pointed at and the state it saw ("Guide pointed at Dark mode · off"). Type or say a short follow-up such as "turn that on", "turn it off", "enable it", "turn on dark mode" or "press it", and Jump Master makes it one step in Background in the same app: you approve it in the usual review, which names the step. Guide itself never acts. If Guide pointed at more than one control, Jump Master asks which one and starts nothing. Before acting, Jump Master checks on a fresh screen that the app, its window and the control are the ones Guide pointed at; if the control is already in the state you asked for, it says so and changes nothing. It presses the control at most once, reads it again, says whether the app now shows it on or off, and goes back to Guide. No model is asked for the step. The pointer is used up by the review, and it expires when you start another task, change or close the app, move or resize its window, clear the activity, or after 10 minutes. To act again, ask Guide again.

## Carry items to another app

When you ask a task to take information from one app to another ("take the dates from this message and prepare a calendar draft"), Jump Master asks the model to read the items in the app you shared and list them instead of switching apps. When it does, the home screen offers **Carry to another app** once the task is done. The review shows each item in the model's words: keep, edit or drop each one, choose the other app from the list of open apps (a suggestion from the task is only a hint) and say what to do there. **Review task** moves to that app and opens the usual review, where the task shows exactly the items that travel. Only those items go with it, as text in the task. The first app is no longer shared, and nothing else from it goes along: no earlier replies, no clipboard, no screenshot of the screen. The new task shares only the app you chose, and anything it would send, invite to or publish still asks you separately. **Cancel**, **Don't start** or closing the other app first leaves the other app untouched.

## Limits

- Background never moves your real mouse pointer; Drive does.
- By default, Gemini Live gets the list of controls and can receive a picture if the list is empty or the app stops responding, or if a document is open that the list cannot hold (Word, Excel, PowerPoint, a document whose text is longer than 200 characters, or a page with a Google Docs, Sheets or Slides title). **Follow visual changes** lets it receive pictures alongside the controls. OpenAI Realtime uses pictures.
- Live voice sends your microphone audio to the Live service while a session is on. Hands-free requests and dictation send only the text Windows or the offline model makes of your speech.
- Hands-free requests and dictation use Windows English speech recognition.
- With speakers, the microphone is not sent while a Live reply plays. Wear headphones and turn on **Headphones: talk over the reply** (Settings, Live voice timing) to interrupt.
- A pause of close to a second in the middle of a sentence can end your request in Live. Set **Pause before acting** (Settings, Live voice timing) to Patient.
- Whether an app works depends on Windows screen capture, permissions, how well the app describes its controls to Windows, and your monitor layout. An app that exposes no controls cannot be pointed at by name.
- In File Explorer, a partial filename can lead to the wrong item. Use the full filename.
- Windows Terminal and Store apps that Windows draws inside a shared frame, such as Calculator and Settings, cannot be chosen as the shared app. Use Whole desktop with Drive.
- Password fields are found only where an app marks them. Other secrets on screen can still be sent.
- Esc twice is not heard in apps that run as administrator. Use Stop there. Turn on Run as administrator (Full access, one at a time, under More settings) only when you need Jump Master in those apps.
- Desks start signed out and cannot work in Excel or PowerPoint. The [Desks guide](DESKS.md#limits) lists the rest.
- The safety gate cannot guarantee that every model action is safe.
- Full drawing tools and conversations that last between sessions are not included.

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Live voice does not hear you while it speaks | With speakers, the microphone is not sent while a reply plays | Wear headphones and turn on **Headphones: talk over the reply** in Settings, **Live voice timing** (under More settings), or wait until the reply ends |
| Live voice acts before you finish a sentence | A pause of close to a second mid-sentence counted as the end of your request | In Settings, press More settings, then in **Live voice timing** set **Pause before acting** to Patient |
| Jump Master cannot click inside a window | The app runs as administrator, or it is minimized | Restore a minimized window first. For apps that run as administrator, see [Full access](#full-access) |
| An app is missing from the app list | Windows Terminal and Store apps drawn in a shared frame (Calculator, Settings) cannot be chosen | Use **Whole desktop** with Drive |
| Ctrl + Space does not open the companion | Another program owns that shortcut | The tray menu shows the shortcut in use. Choose another in Settings, **Shortcut to open the companion** |
| Offline speech (Parakeet v3) is unavailable | The Microsoft Visual C++ Redistributable (x64) is missing; Settings says so | Install the x64 Visual C++ Redistributable, then open Settings again |
| A reviewed step fails with `stale_target` | The layout, a form value or the process changed after the review | Run the task again on the current screen. A review also expires after 10 minutes, or after 45 seconds where a change could not be noticed |
| Ollama or LM Studio does not answer | The server is not running or the model is still loading | Run **Check setup** in Settings. Jump Master uses port 11434 for Ollama and 1234 for LM Studio |

## Developer rebuild

Use PowerShell 7 in the checkout root, Git, Python 3.11+ with pip, a recent Rust MSVC toolchain, Visual Studio C++ Build Tools, a Windows SDK and .NET Framework 4.8. The scripts also recognize project-local Rust in .tools. The first build downloads pinned Python, wheels and WiX. Run these commands in order.

    ./pc/engine.ps1
    ./pc/ui.ps1
    ./pc/package.ps1
    ./pc/verify.ps1 -Fixture -Voice

The output is under dist. The desktop and MSI share the release number in pc/VERSION. Rebuild the desktop after changing that file. The installer is per user. For another local build with the same MSI version, uninstall the old one first. Check SHA256SUMS.txt against Get-FileHash for file integrity. Omit -Fixture to skip the temporary window tests and -Voice to skip the synthetic speech checks. The fixture tests cover two simultaneous app instances, separate action review (Send, and Confirm with --confirm) and a loopback model with malformed and truncated responses. On a PC with English Windows speech installed, run JumpMaster.exe --check-voice from a writable test folder to transcribe synthetic speech into voice-check.txt without activating a microphone. Run JumpMaster.exe --check-live to test addressed speech, playback suppression, muted typing and late partial results with synthetic input. This test requires a default Windows audio output. Run JumpMaster.exe --check-session for a continuous synthetic English audio stream, two spoken turns, a muted typed request, unmute and end. This test does not open a microphone. The screen benchmark accepts two native executable paths, for example, runtime/python.exe -I -B pc/bench_screen.py OLD.exe NEW.exe from an appropriately staged checkout. It prints one row a client: the time from a change in the window to the first frame that shows it, the time from that frame to the action, and the frames and megabytes sent a minute while nothing changes, next to the client's caps of 240 frames and 123 MB a minute. Add --json results.json to keep the numbers. [QA-0.4.1.md](QA-0.4.1.md) and [QA-0.4.2.md](QA-0.4.2.md) list the Windows checks behind 0.4.1 and 0.4.2, with a slow review run (PC_SLOW_REVIEW=1 with pc/review_test.py) and a worker shutdown check (pc/check_workers.py, developer Python with psutil).

### Run the desktop beside an installed copy

After a full Windows build, copy the runtime and native client into a new directory and compile the preview.

```powershell
New-Item -ItemType Directory dist/DesktopPreview
Copy-Item dist/JumpMaster/runtime,dist/JumpMaster/freefall-windows.exe,dist/JumpMaster/LICENSE.txt dist/DesktopPreview -Recurse
./pc/ui.ps1 -BuildName DesktopPreview -DesktopPreview
./dist/DesktopPreview/JumpMasterDesktopPreview.exe
```

The preview uses its own instance and stores desktop settings in `%LOCALAPPDATA%\JumpMasterDesktopPreview`. It skips global shortcuts, startup registration, Full access, the MCP endpoint and the updater. The preview still controls real apps and can use network providers. Use the practice window for experiments. Close the preview before rebuilding it.

## Jump Master workspace preview

Open **Workspace** at the top of the window while no task is running. The preview is for local documents. It never starts a model, watches another window or opens a microphone on its own. The page opens with your notes and the commands most people use. **More**, in the list and above the note, shows the others named below. With no key saved, Workspace appears at the top only if notes are saved on this PC.

Press **Ctrl + S** to save a note or **Ctrl + N** for a new one. **Unsaved edits** appears beside the save button as you type. When you switch drafts or close the workspace, choose **Save note**, **Discard edits** or **Keep editing**. If you cancel a version review or saving fails, your draft stays open.

### A Monday briefing without a key

1. Select **Try a sample brief**. Turn on **Check draft**. The sum is wrong. Choose **Locate** to see where, then **Review fix**. Compare the two versions and apply the correction. **Save note** keeps the draft.
2. Open **Team**. Read the shared brief and choose **Run team**. Offline tools extract an outline, actions and risks in separate processes using headings and keywords. Edit any result. **Check sources** compares the edited results with the brief as it was when you chose Run team. It shows the first matching line after trimming whitespace, flags different wording and highlights numeric strings absent from the input. It cannot verify factual accuracy or infer equivalent quantities. **Use as brief** copies that result into the input for a new round. **Collect results** previews the change before replacing your draft. Cancel to keep editing the results.
3. Save the new version. **History** lets you compare an older version and restore it as a new edit. Each note retains up to 20 earlier versions. This undo covers workspace notes only.
4. Select **Teach**. Add a line at the end of the example such as “Prepared for {{input}}”. Capture that step. Review the captured text and name the recipe. Use **Recipes** to supply a client name, rehearse and apply to a draft. For replacements, the original line or group of lines must match exactly once. Up to twelve steps can run together. A failed step leaves the editor untouched.
5. Close the workspace and reopen it. Press **Ctrl + F** to search saved notes. Every word must occur somewhere in the title or text. Press **Enter** to open the first result. **F3** and **Shift + F3** move between matching words in the open draft, including unsaved edits. Use **Last answer** after a completed desktop task to bring its latest reply into a new draft. Nothing is imported automatically.

Choose **Past versions** after entering search words to find text removed from saved notes, including notes you renamed. Every word must match the same earlier version. Review up to 50 recent matches beside the current saved text. **Open as copy** creates an unsaved draft and leaves the original note and its history unchanged. Deleted notes are excluded.

### Parallel model tasks

Choose **Run only** under one task to start it by itself or retry it after a stop. Only that task uses a request when you choose a model. Other results and edits stay in place. With the same brief, a failed or stopped run keeps the previous result. If you change the shared brief, run the whole team to keep the source comparison consistent.

To use your own server, first choose Ollama or LM Studio in Settings and enter the model name. Team supports HTTP on 127.0.0.1 or localhost with a /v1 base path. It shows the destination port before you approve. Choose the server in Team, check the input and edit the three instructions. Each worker sends the brief and its own instruction. A server can forward text or process requests sequentially. Check how yours is configured. The app sends no screen images, history or keys in this mode.

In **Team**, choose **Check sources** and select **New figures** to see lines containing numbers absent from the original brief. **Changed wording** shows all lines without an exact match, including lines with new figures. **Exact matches** shows the first source line for each match. Filter by task to review one result at a time. These filters leave the draft and results unchanged.

To keep one edited result, choose **Save a result** after the workers finish. Select the task, check the text, give the note a title and choose **Save note**. This creates a separate encrypted note in Project memory. Your open draft and the other results stay in place.

The three text workers run as your Windows account. They have no desktop-control tools. Their outputs are editable text. Stop closes the selected client process. A server that already received a request might still finish it. There are no guest operating systems or unattended jobs in this preview.

### Data controls

Saved notes, revisions and recipes share a Windows-account-encrypted file at `%LOCALAPPDATA%\FreefallPC\workspace.dat`. This follows the existing app data path. Software running as your Windows account may be able to read the data. Save deliberately. Text you teach, including example text replaced by a rule, can remain in a recipe even after a note is deleted. **Clear notes** removes saved notes and revisions. Delete recipes separately under **Recipes**. These controls do not erase backups. The file has a size limit of eight million serialized characters. A failed save keeps the draft open. Avoid opening preview data in earlier experimental builds.

**Check draft** runs only in the open workspace and starts off every time. It flags repeated lines, unresolved inputs, simple decimal additions and dates written as YYYY-MM-DD followed by an English weekday. It can miss mistakes. Corrections require review.

Paste a spreadsheet range into the draft to check column totals. Include a header, at least two labeled rows and a final row labeled **Total**. Keep the tabs between cells. The hint shows the column number, line range and sum. Choose **Locate** to select the suspect value or **Review fix** to preview a change to that cell in the draft. Columns with blanks, formulas, currency symbols or thousands separators are skipped. The original spreadsheet stays untouched.

### File checkpoints

Under **Files**, the heading shows how many of the 20 checkpoint slots are in use. **Delete checkpoint** frees one slot. When more than one checkpoint has the same stored path, **Clear this path** removes that group after confirmation. These actions leave files on disk unchanged. Copies in other checkpoints, renamed paths and separately saved notes may still contain earlier text.

In **History** or **Files**, choose an earlier version and select **Recover changes**. Move between edits, select the earlier lines you want, then choose **Preview draft**. You can keep newer changes elsewhere in the document. **Use draft** leaves the saved note or external file untouched. Review and save separately. File recovery stops if the file was replaced or changes during review.

In a side-by-side review, **Next change** (F7) and **Previous change** (Shift + F7) jump between changed lines in both columns. The complete text stays visible. Large rewrites may appear as a single block. The same shortcuts work when reviewing a note version, recipe, suggested edit or team draft.

Under Workspace, choose **Files**. **Read into draft** reads a selected local UTF-8 .txt or .md file of up to 32,000 characters. To update an existing file, choose **Update from draft**, select the destination, inspect both versions and confirm. No Save note operation writes to a source file.

**Save as copy** creates a new UTF-8 .txt or .md file from the current draft. Review the path and text, then choose **Create file**. This copy is plain text outside the encrypted workspace. It cannot replace an existing file and uses no checkpoint slot. The draft remains open with its previous save status. If writing is interrupted, check the destination for an incomplete file.

The app takes an exclusive handle and checks the bytes against the preview. It stores a Windows-encrypted checkpoint before writing through that same handle. This is an in-place write. A power loss can leave a partial file. Keep separate backups. If the bytes no longer match, use **Open original as draft** to inspect and recover earlier text. **Preview restore** requires an exact match and creates another checkpoint. Recovery of the original is byte for byte. History holds up to 20 changes within the shared storage limit. Each stored change includes the path and both versions. **Clear file history** clears all checkpoints without altering any external files. Removing a note does not clear file history.

Use ordinary files on a fixed local drive. The workspace refuses multiple hard links, symbolic links and junctions, files that are only online, alternate streams and unsupported formats. Files that OneDrive keeps on this PC work. A local folder can still sync through other software. Close other editors and check that you trust the destination folder.

### Project recall

Choose **Context** beside a match to read up to two lines above and below it. The draft includes only checked matches and their citations. Before showing context or preparing a draft, Jump Master checks the source files again. If a selected file changed, was replaced or cannot be read, search again to refresh the results.

Choose **Project recall** and select up to 30 ordinary .txt or .md files. Each search reads those exact paths locally. Press Enter in the search field or choose **Search** to match words in a line or file name. Closing the dialog cancels the remaining search work. **Follow ups** finds English action, meeting and question cues. It can miss items. Up to 20 hits per file and 60 total are shown. Check a few lines and choose **Draft selected** to bring a copy with names and line numbers into the editor. Review it before any handoff. Other apps can replace a document at the same path. Confirm the source before relying on it.

The list lasts for this dialog unless you choose **Save links**. This stores the paths for seven days in the encrypted workspace. Expired saved paths are purged the next time Project recall opens. You can remove a link or forget all saved paths sooner. No content index is kept. Forgetting a link leaves the original file, separately saved notes, recipes and checkpoints alone.

The file preview also records the opened file's Windows identity. Replacing it with another file, even one with identical text, invalidates the preview. At the 20-change limit a matching restore can exchange that checkpoint for its inverse. A separate confirmation is needed to preview an empty or whitespace-only replacement.

### Use several values in one recipe

In **Teach**, add a line such as **Prepared for {{input:client}} by {{input:owner}}**. Repeat a field wherever the same value belongs. Use up to eight distinct fields, including the original **{{input}}**. Names are case sensitive. Start with a letter and use up to 24 English letters, digits or underscores.

To change a name that varies across notes, start with a draft containing `Owner {{input:previous}}`. In **Teach**, change that line to `Owner {{input:next}}`, capture the step and save the recipe. Open a note containing `Owner Maya`, choose the recipe and enter `Maya` for the old name and `Ali` for the new one. **Rehearse** previews `Owner Ali`. A missing line, two matching lines, or both the literal template and the filled line stop the edit.

Older recipes keep their original matching behavior. To make an old rule ask for a value that appears only in the line to find, capture that step in a new recipe. Older builds cannot import the new `replace-fields` operation.

Capture the step and save the recipe. In **Recipes**, fill in each value, choose **Rehearse** and review the draft. Switching recipes clears the fields. Rehearsal values stay out of the saved recipe and its export. Any text you type directly into the teaching example can be captured.

Choose **Review steps** to see the draft before and after each edit. If a step fails, the preview opens at that step and shows the rule beside the text it tried to change. Earlier steps remain available for inspection. Only a successful rehearsal can be applied to the draft.

### Share a text recipe

Open **Recipes**, choose a recipe, inspect the complete captured rules and choose **Export**. Choose a local fixed drive for both export and import. The new .txt file is unencrypted and limited to 512 KiB. It contains the name and the exact sample fragments in every rule. Remove private material before sharing. The app will not overwrite an existing file or upload it.

**Import** accepts a versioned text recipe with up to twelve additions or exact replacements. Review the source, contents and name before saving. An import cannot run code or request permissions. It is unsigned. Rehearse before applying it to a draft.

### Build the offline Jump Master preview

After building the Windows package, run `pwsh -File pc/preview.ps1`. This creates a new folder and ZIP under dist. Use `-SourceName` to specify the packaged runtime folder under dist and `-BuildName` to select a fresh output folder. The script runs the desktop walkthrough in a temporary profile before packaging. See [WORKSPACE.md](WORKSPACE.md) for the preview guide and separate storage location.

### Preview a change to a chart

Open **Workspace → Visit chart**. Select a day on the line or use the day list.
Choose **Try fewer school visits** and use the slider or arrow keys. Keeping 50%
on Saturday shows 2,080 visits. The source still contains 2,460. Choose
**Explain original** to drop the scenario, then **Add caption** or **Discard preview**.
Esc dismisses a proposal first. **Undo caption** removes the caption. The sample
runs locally without a model or microphone. Closing the window clears the exercise.

**Paste visits** opens a separate chart for selected spreadsheet values. Copy
seven rows in Monday to Sunday order. Use three tab-separated columns for
weekday, total visits and school visits. Use whole numbers without separators,
no headings. A pasted week is a snapshot. Reopen it from fresh rows after
editing Excel. Add a caption and choose **Save report** to create a new,
unencrypted HTML file with the original totals and the caption, which includes
school counts. The app checks the bytes it wrote and refuses to overwrite a
file. Undo only affects the open chart.

After adding a caption, **Present chart** opens a separate local window.
Choose **Show for one minute** to show seven totals and the caption, including
any counts in that sentence. The window starts no screen sharing. To present
in a meeting, share only that window, never your desktop. Esc or **Hide now**
clears the view. Leaving the window, a session, display or power change, or
the timer also clears it. Stop sharing before closing the blank window.
The timer runs on the app thread. A stalled app may delay clearing. The app
cannot detect a new guest or remove a screenshot someone already took.

### Rehearse arrivals

Open **Workspace → Rehearse arrivals**. Both buses unload 32 people at
10 am. The entrance holds 40 and admits four people per minute. **Clear
walkway** moves the second arrival six minutes later in the model. Try another
group size, change the entry rate or open a second entrance. The figures
describe the instant the second bus unloads. This is an offline exercise
with fictional assumptions. It cannot predict safe capacity or control doors.

### Redirect a chart preview

In **Visit chart**, type a phrase and press Enter, or choose **Speak once**
for one English request with Windows speech recognition. Try “keep half”,
“remove school visits”, “wait, keep them, just explain the spike” or
“discard preview”. These are local commands with a fixed vocabulary. They
change only the preview. Adding a caption, exporting and presenting still
take a separate button press. **Stop** or Esc ends listening. Switching
windows or changing the selected day also ends listening. No key is used.

### What if we cut travel by 10%?

In **Workspace**, choose **What if** on an empty draft to try a sample budget.
For your own budget, paste two spreadsheet columns (label and amount, no headers)
into a draft. Select the complete rows you want to compare, or use the entire note.
Use 2 to 100 unique labels and nonnegative amounts with up to two decimal places.
Use a decimal point and omit currency signs and thousands separators.

Type **cut travel by 10%** or **set travel to 500** using the exact row name.
Select a row and try **total 2800** to reach a target by changing that row alone.
To spread the change, try **Get to 2700 without changing rent**. This keeps
the current rent for that request and divides the rest in proportion to the
other amounts in the preview. With the sample, travel becomes 450, supplies
300 and software 150. Zero rows stay at zero. The largest fractional cents
receive the spare pennies, with ties going to earlier rows. Undo reverses
the whole split in one step.

The two bars show the original and proposed amounts. Percentages always refer to
the original amount. Undo steps back, Reset returns to the source and Esc closes
the preview. **Review draft** shows both versions before you apply the change.
Only the draft changes. Ctrl + Z reverses it. Saving the note is a separate step.

To try the same preview directly from desktop Excel, select a single rectangle
of label and amount cells. Use visible, unmerged rows with plain values. In
Jump Master, choose **Local commands**, select Excel in Guide, Background or
Drive and run **preview budget**. Check the workbook, sheet and range before
choosing **Read selection**. Jump Master reads the selection coordinates first
and asks before reading cell values, including rows outside the viewport.

The preview is a snapshot. Later changes in Excel do not appear in it.
**Review changes** lists just the affected rows and total. Close the preview
to discard it. This command never writes to the source workbook.

To keep a scenario, choose **Review export** from a draft preview or
**Review changes** from an Excel preview. Check the changed rows and expand
the unchanged rows to see everything included. **Save a copy** writes a new,
unencrypted .xlsx file with all rows in source order, original and proposed
amounts, differences and totals. Use a new filename. The workbook contains
static values, without formulas, macros or links to the source. Saving a copy
does not apply changes to a draft. Undo and Reset only affect the preview.

Choose **Present totals** after making a change to open a separate, initially
blank window. **Show for one minute** displays only the two totals and their
difference. Esc, **Hide now**, losing focus, locking the PC or changing the
display clears the figures. A cleared window cannot restart. If using a call,
share only that window and stop sharing before closing it. Jump Master does
not start a call, share a screen or detect who is watching.

### Fit a selection on one page

In **Ask on this PC**, choose **Fit this on one page** with a selection or
up to 8,000 pasted characters. With neither, try the sample. Move the line
spacing control. The preview keeps the text at 12 points and uses US Letter
paper. If it overflows, check the start of page two and adjust the spacing
or shorten the source. Saving stays disabled until the whole text fits.

**Save one page** writes a new unencrypted image PDF using the exact image
you reviewed. The copy preserves the layout, loses selectable text and
omits the original formatting. No printer or document editor is used.

### Dictate a question or interrupt a reply

Choose **Dictate** in Ask or **Ask a local model**. Windows English speech
recognition listens for one question for up to 12 seconds. A recognized
phrase replaces the draft. Check it before pressing **Try** or **Ask model**.
Dictation alone cannot send a request or approve a change. Typing, switching
apps, **Stop** or Esc cancels the microphone. Dictating while waiting for a
model stops that request first. A late reply cannot replace the new draft.

### Ask a local model

**Try** still runs the built-in previews without a model. For other questions,
set up Ollama or LM Studio on this PC and select a local model in Settings.
Choose **Ask a local model** from Ask, a chart or a budget. Check the service
and expand the material before choosing **Ask model**. Each request sends
the displayed snapshot, your question and up to four previous turns from
this dialog to that loopback service. Check its retention and forwarding
settings first. No desktop capture, model key or background task goes along.

You can ask a follow-up or clarify a reference. For example, ask how Saturday
would look without school visits, open the proposed preview, then ask how
Friday compares. The current chart row, slider or draft goes with the chart.
A budget includes both columns of amounts. A model reply is unverified text.
Only a recognized suggestion offers **Preview**. The app calculates the
result locally. The model cannot accept a caption, write a file or send input.
**Stop** cancels the local worker and ignores any late reply. Closing the
dialog drops its conversation. The local service may continue processing.

### Point to text in another app

Open **Ask on this PC**. Choose **Point to a selection**, switch to the
other app, select text and point inside the selection. Press **Ctrl + Alt + J**
within 30 seconds to read it once. Check the app and the imported text before
asking. **Clear source** releases it. The shortcut exists only while armed.

This works with a visible text selection exposed through Windows UI Automation,
including plain paragraphs and tab-separated rows. It reads up to 8,000
characters. Hidden apps, password controls and selections without a matching
visible rectangle are refused. Paste the rows yourself if the app cannot
provide them. Use the Excel tool below for a native chart.

The preview uses a snapshot. Keep that selection in place. Before writing a
new copy, Ask checks the window, control, location and text again. A change
or a failed check blocks the save. Ask never types into the source app.

### Ask about selected work

In Workspace, select complete tab-separated rows or leave the draft unselected
to use the whole note. Choose **Ask selection**. The question determines which
controls appear. **Cut travel by 10%** opens the budget comparison. For counts,
paste [this example](../research/interaction/question.tsv) including its headings.
Try **What if Saturday had no school visits?** The ring identifies the source.
Try **keep half** or **keep 25%**. Type **What about Sunday?** to try that
same percentage on Sunday. Type or say **previous row** to return to Saturday,
then **Wait, keep the numbers. Just explain the spike.** The slider disappears.
The proposed caption uses the original values and compares the previous row.
**Next row** now proposes a caption for Sunday. Esc discards the proposal.
Speech uses fixed phrases. Type row names exactly as they appear in the table.

To compare two specific rows, type **Compare Saturday with Thursday**. In the
sample, Saturday had 970 more visits. School visits account for 600 of the
difference and other visits for 370. The figures describe the original
counts. The table cannot tell us what caused the change. **What about Sunday?** keeps
Thursday for comparison. **Compare with Monday** changes the comparison row.
The proposed caption names both rows. **Explain this** returns to the usual
comparison with the preceding row.

Before **Add caption**, choose **Shorten** or say **make it shorter** to
keep just the two labels and signed differences. **Show details** restores
the original figures. If you move to another row, the differences update.
The format you approve carries through to the saved copy.

**Present chart** opens a blank window after **Add caption**. By default a
selection chart shows its heading, the caption and only the named labels
and totals. Check **Include all** to also show every other label and total
once. The seven-day Visit chart continues to show all seven days. Position
the blank window before **Show for one minute**. If someone joins, press Esc
or **Hide now**. Moving the window clears a live chart or budget. This is
a manual privacy control. The app cannot see who is present and starts no
screen sharing.

You can use your own headings. Select 2 to 31 uniquely labelled rows under
three distinct headings. The second column is the total and the third counts
a subset of it. Use whole numbers. Try **what if west had no returns?** for
a table of region, orders and returns. Click another point or use the row
list to start a fresh question. When peaks tie, choose one explicitly.

**From Excel.** In **Local commands** choose Excel and Guide. Select the three
columns with headers, or select an embedded Excel line or clustered column
chart of the same table. Ask **what if Saturday had no school visits?** directly
in the companion. Check the sheet and source range before approving the read.
The temporary chart opens on the Excel monitor. For a range with the active
cell in a data row, **explain this** uses that row. For two columns of costs
without headers, **cut travel by 10%** opens the budget comparison directly.

Chart support is deliberately narrow. Jump Master inspects the chart's two
series references to identify the source. Both must use the same label range
and consecutive columns under their headers in the current worksheet. It
does not evaluate formulas. Use plain visible cells in an unprotected,
macro-free workbook without external workbook or OLE links. For unsupported
charts, select a qualifying table instead. No model receives the question or
values on this route.

**Keep a caption.** [Try the sample Excel workbook](../research/interaction/question.xlsx).
After asking a chart question and checking the original numbers, choose
**Add caption**, then **Save chart copy**. Select a new .xlsx path. Jump Master
checks the original data again and saves a new table, two-series line chart
and caption. The file includes all three selected columns. Other workbook
contents, formatting and macros are left out. It is unencrypted.

**Undo saved caption** removes the caption from that file only while this
preview remains open and the entire file still matches. Close Excel first
without saving. **Undo caption** affects just the preview. Closing the
preview discards its temporary controls and leaves any saved file intact.

**Ask about a paragraph.** Select a passage in a Workspace draft, choose
**Ask selection** and type **make this less formal**. Try “Please do not
hesitate to call at 15:30.” Underlined phrases are suggested replacements.
Switch between the original and proposed text and deselect individual edits.
Review before applying to the draft. Ctrl + Z reverses the change.

In **Local commands** with Guide, choose Word or Notepad with one visible
window. Select up to 8,000 plain text characters in the document and ask the
same question. Jump Master asks before reading the selection via Windows UI
Automation. It uses a small local English phrase list. You can save a new
plain text file after a second selection check. Word formatting is excluded.
You can also select a tab-separated count table with headings and ask the same
chart questions as in Excel. If an app does not expose one selected text range,
use a draft. The source document and clipboard stay untouched.

**Compare local times.** Ask **find a time for New York and Berlin** in
Workspace's **Ask selection** or the companion in Local commands with Guide.
Name just one city to compare it with your PC. The comparison uses the
question and system time zones only. It does not inspect the selected document,
calendar, contacts or availability.

Use the arrow keys or drag to try 30-minute slots at 15-minute intervals.
Both dates and UTC offsets follow the time-zone rules on your PC. The dark
strip marks starts that fall entirely within 09:00 to 17:00 in both places.
The date starts tomorrow in the first city. Weekends are included. Save a
new tentative .ics file if useful. No invitation is sent. Supported cities
are Berlin, London, Paris, New York, Chicago, Denver, Los Angeles, Tokyo,
Singapore, Sydney, Mumbai and Dubai.

### Try the whole idea without setup

Choose **Ask** on the home screen, or press **Ctrl + J** while the main window
or companion has focus. If you already assigned Ctrl + J to summon the
companion, use Ctrl + Shift + J for Ask. It works without a provider key. Click a question or
type it. The question determines which controls appear. Try the Saturday
question, then **keep half** and **wait, keep the numbers, just explain the
spike**. Esc dismisses the current proposal and Esc again closes the answer.

**Use your own text or rows** lets you paste material from another app.
Clearing it switches back to fictional samples. This window never reads
another app. Use **Local commands** for a live selection in a supported app.
The microphone starts only when you choose **Speak once** inside a chart.
Closing the question window discards the scratch text. Save a separate file
to keep an answer. For reliable caption undo choose a local, writable folder.
Cloud placeholders, links, read-only files and changed copies are excluded.

**Mark the chart in Excel.** A comparison on an unsmoothed embedded line chart
also tries to draw a temporary click-through ring and dashed alternative
over the source. Excel must identify the original series and point at the
calculated coordinates. The app rechecks the approved range while showing
the mark for up to ten seconds after an adjustment. Leaving the preview,
changing the target or asking for a caption clears the mark.

Try it on the primary display at 100% Excel zoom with the sheet scrolled to
the top left, one pane, equally spaced categories and a linear value axis
starting at zero. Leave space alongside the chart. If position or data cannot
be confirmed, use the separate preview. No Excel graphic is edited.
