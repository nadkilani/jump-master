# Jump Master design

This file decides how Jump Master looks and reads. It applies Nad's design brief
("What good design is, to Nad", 16 December 2026) to a Windows desktop assistant.
Where the two differ, this file wins. Where this file is silent, the brief applies.

Read sections 1 to 3 before changing any screen. Record visual decisions in section 9.
Use the [Windows experience review](UX-QUALITY.md) to test a change from start to finish.

## 1. Direction

**Checklist.** A pilot's checklist beside your work: plain ruled lines that say what
will happen, in order, and one signal colour that only ever means Jump Master can see or
act on your screen right now.

What that means on screen:

- The person's own apps are the content. Jump Master takes the least room that still tells
  the truth about what it sees and does.
- A task reads as a short list of lines: what Jump Master will do, then what it did.
  Ruled rows, no cards.
- Colour is off until Jump Master is live. When an app is shared or an action is running,
  the signal colour appears on the status line, the edge of the shared window and the
  main window's Stop button; on the pill it is only the level meter or the state dot. When
  nothing is shared there is no colour on screen at all.
- One typeface, Segoe UI Variable: Display for headings, Text for everything else.
  Tabular figures for times, counts and coordinates.
- It follows Windows: light or dark from the system setting.

Status: recommended on 17 December 2026 and not yet picked by Nad. Two alternatives are
rendered next to it for comparison (section 9).

## 2. Never

- Gradients as decoration, glass, blur, glow. The wave on the home screen and the
  glowing orb go.
- Purple, sparkle icons, emoji as icons.
- A rounded box inside a rounded box.
- Colour that means nothing. The signal colour is not a brand colour and is not used
  for labels, chips, links or the logo.
- Two filled buttons in one view.
- "AI-powered", "smart", "magic", "seamless", "insights", "supercharge", "unlock".
- Exclamation marks, em dashes, title case, ellipses used for mood.
- Tours, coach marks, "how this works" notices, a heading over one item.
- Fake progress: invented percentages, a spinner with no named work.
- A fact shown twice on one screen. Shortcut hints are the usual offender.

## 3. The system

All of this lives in `pc/Theme.cs` (tokens) and `pc/Ui.cs` (components). No colour,
size, radius, font or duration is written anywhere else. `pc/tests/test_tokens.py`
counts the exceptions and the count may only go down.

### Colour

Neutrals plus one signal. Two palettes with the same token names.

| Token | Dark | Light | Used for |
|---|---|---|---|
| `Ground` | `#0D0F12` | `#F5F5F0` | Window background |
| `Raised` | `#16191F` | `#FFFFFF` | The task field, secondary keys, menus, the companion |
| `Line` | `#262C35` | `#DADAD0` | Hairlines and rules (decoration) |
| `Edge` | `#646C78` | `#84877F` | The border of a field or menu: at least 3 to 1 on `Ground` and `Raised` |
| `Ink` | `#F1F3F6` | `#121417` | Text, icons, the filled button |
| `InkSoft` | `#9AA3B0` | `#525962` | Secondary text, labels, quiet nav |
| `InkFaint` | `#858F9D` | `#606873` | Placeholder, disabled |
| `Signal` | `#FF9F10` | `#C2410C` | Live: sharing or acting. Nothing else |
| `OnSignal` | `#0D0F12` | `#FFFFFF` | Text on a signal fill |

- The filled button is `Ink` on `Ground` reversed (ink fill, ground text). It is not
  coloured. While it cannot be pressed it is `InkSoft` on `Line`. While a task is live the main window's one filled button is Stop, in `Signal`.
  The pill has no filled button: its Stop is a quiet outlined button.
- An error is said in words on a ruled row with a plain "Problem" label. It is not red.
- Text contrast is at least 4.5 to 1 against its background in both palettes, checked
  by a test, not by eye.

### Type

| Token | Family | Size | Used for |
|---|---|---|---|
| `Heading` | Segoe UI Variable Display, Segoe UI, semibold | 34 | The home screen's heading, and the Live state |
| `SayLarge` | Segoe UI Variable Display, Segoe UI, semibold | 22 | Page headings: Settings, Workspace, the review |
| `Large` | Segoe UI Variable Text, Segoe UI | 17 | Start Live, Stop, Mute; what was heard and said during Live |
| `Say` | Segoe UI Variable Text, Segoe UI | 16 | What Jump Master tells you: answers, the plan in words |
| `Body` | Segoe UI Variable Text, Segoe UI | 14 | Controls, rows, settings |
| `Small` | Segoe UI Variable Text, Segoe UI | 12 | Labels, the status line |
| `Figure` | same as `Body`, tabular figures | 14 | Times, counts, coordinates |

Two weights: regular and semibold. No italics, no all caps, no letter spacing tricks.

### Space, shape, motion

- Spacing: 4, 8, 12, 16, 24, 32. Label to field 8. Row to row 12. Section to section 32.
- Radius: 6 on controls, 10 on the window-level surfaces (the task field, large buttons,
  the companion, menus). The pill is a capsule: its radius is half its height, and its
  buttons are capsules too, concentric with it. Nothing with a radius sits inside
  something with a radius.
- Borders: 1 px `Line`; a field or menu you type in or pick from has a 1 px `Edge`. One shadow: the soft one under the companion bar (`Theme.BarShadow`).
- Motion is allowed only for a change of state or place: at most 200 ms, eased out, no
  bounce, no overshoot, and a new change takes over from where things are. Words
  cross-fade in 120 ms (`Theme.Motion`); the pill moves and changes width in 200 ms
  (`Theme.Slide`). Never decoration, never a loop or a pulse: the live indicator is a steady
  dot. Windows "Animation effects" off means every change is instant.
- Controls keep their size and place between screens.

### Components

One per job. If a job has no component, add it to `Ui.cs` first.

| Job | Component |
|---|---|
| The one main action in view | `Ui.Primary` |
| Any other action | `Ui.Secondary` (bordered) or `Ui.Plain` (text) |
| Typing | `Ui.TextField` |
| On or off | `Ui.Toggle` |
| One of a few | `Ui.Choice` |
| A group of settings | `Ui.Section` (a heading and ruled rows, no box) |
| Facts about one thing | `Ui.FactLine` (values joined by " · ") |
| Something the person must know to choose | `Ui.Note` (one sentence, no box) |
| A step in a task | `Ui.Row` (label, text, optional figure) |

Scroll bars, check marks, menus and focus rings are styled once in the theme. A default
grey Windows scroll bar on a dark window is a defect.

## 4. Words

The voice is an organized friend who is good with computers. Sentence case. Numerals
for counts. No em dashes. A line stays only if it changes a choice the person makes.

One word per thing:

| Say | Not |
|---|---|
| task | request, job, session, prompt |
| app | window, target, program, application |
| share | capture, grant, attach |
| model | provider, vendor, engine, vision model ID |
| key | API key, token, credential (in the interface) |
| step | action, command, line |
| Try it | Dry run, preview, demo run |
| Show me | Guide |
| Do it | Background |
| Practice screen | Simulated screen, offline demo |

(The three modes keep their code names in code and tests. The last four rows are a
recommendation and wait on Nad's wording, see section 9.)

- Buttons say what they do: "Share Notepad", "Stop", "Delete history". Never "OK",
  "Submit", "Continue".
- Labels say what the value is: "Shortcut to talk", not "Hold to dictate".
- The status line is one line of facts: `Sharing Notepad · Try it · 0:42`.
- A shortcut is shown once, next to the thing it triggers.
- Errors say what happened and what to do, in that order, in one or two sentences.
- First screen budget: 40 words on the home screen, 12 in the companion, not counting
  what the person typed.

## 5. Honesty

These are rules, not style.

- What is shared is always visible, in words, while it is shared: the app's name on the
  status line and a signal-coloured edge on the shared window. Nothing shared means the
  line says "Nothing shared".
- A plan looks like a plan and a done step looks done. Planned steps are `InkSoft`;
  a step that ran is `Ink` with its time.
- A practice run is marked once per task, on the task's own row ("Simulated"), and the
  fact line names the simulated screen. A fact appears once per screen. It never reads
  as a real app.
- An estimate looks like one: "about 20 s", never "20 s". Unknown is "not known", never
  0 and never a tick.
- Waiting names the real work: "Reading the screen", "Waiting for the model". No
  percentages unless something is counted.
- A step Jump Master could not check is "not checked", never "done".
- Cost and usage figures say where they come from (the model's own count, or an estimate
  from text length) and when.

## 6. Surfaces

- **Home.** The heading "What do you want done?", Start Live (the one filled button) with
  the talk shortcut beside it, a one-line task field, two example requests under Try that fit the chosen app ("See all" lists the rest), and a
  footer with the Live or model service, the mode and the scope as words, and what is shared.
  During Live the heading is the state beside a level meter, then what was heard and said,
  the steps, Stop (signal) and Mute. During Live everything starts at the heading's left edge:
  what you said in quotation marks in `InkSoft`, the reply, then the steps as plain lines, with
  no label column and no rule between them (the labels stay as accessible names). No hero art.
  After a task the heading is its outcome in one line: the first line of the answer, or
  "Done", "Stopped" or the problem in words ("Demo finished" for the demo). The sentence under
  the field shows only when the heading may have cut it. While a task runs, and after the demo,
  the task field is hidden and the activity has its room: running it shows the newest whole
  rows, finished it reads from the first whole row and scrolls.
- **Companion.** Idle, a single 58 px line docked at the top edge: the live dot, the field,
  one voice button (Live when a Live key is saved, else the microphone for dictation), send,
  the reply chevron and close. A second line of facts shows only when it says more than
  "Ready" (a problem, a pause). No taskbar button: the tray icon is the app's place there.
  No orb. Light or dark with the system.
- **The pill.** While Live listens or Live or Drive works, the companion is the only surface:
  a capsule 48 high, as wide as its words need between 240 and 420, centred at the bottom of
  the work area of the display being worked on, its shadow room above the taskbar. It never
  covers the bottom-right corner, where apps put OK and Save. When a planned click or typing
  target falls under it, it slides to the top centre of the same work area, and back when
  the bottom is clear; it never jumps. It says:
  - Listening: the level meter, "Listening · Notepad", and the words heard so far on one
    line (newest words kept, the start cut). Mute (an icon with a name) and Stop.
  - Muted: "Muted · Notepad still shared". Mute and Stop.
  - Working: the state dot, "Working · Notepad", and the step in plain words ("Typing"),
    never coordinates. One Stop.
  - Done: a check, "Done", and the result line for a few seconds, then the idle bar.
  The app is named by its own name, never a process name or number. Its height never
  changes between these states; a click on its words opens the field to type.
- **On-screen marks** (pointer, labels, boxes). The signature mark: one thin `Signal`
  ring and a small label in `Raised`. Used only for what Jump Master is pointing at.
- **Settings.** Sections with ruled rows. Every row is a label, a control and at most
  one sentence. Fields and menus share one height and one radius.
- **Approval.** What will be done, to which app, as a fact line. Two buttons that say
  what they do. The safe choice is the default and is the bordered one.
- **Teaching.** Inside the product's own states: the empty activity list says what a
  first task looks like; the first shared app explains the edge colour once. No tour.

## 7. Checks

| Check | Where |
|---|---|
| No colour, size or font outside tokens; count only goes down | `pc/tests/test_tokens.py` |
| Contrast of every text token pair in both palettes | `pc/tests/test_tokens.py` |
| No banned word, exclamation mark, em dash or title case in interface strings | `pc/tests/test_words.py` |
| First screen word budgets | `--check` self-test, written to `check.log` |
| One filled button in each snapshot state, none on the pill | `--check` self-test |
| The pill's shape (48 high, 240 to 420 wide, centred), its place and its clearing move | `--check` self-test, `pc/tests/test_display_layout.py` |
| Every screen rendered on a real Windows runner, light and dark | `windows` workflow, `shots/` in the build artifact |

A passing check is not a look. Every change to a screen ends with someone opening the
new snapshot from the Windows runner and reading it cold.

## 8. Before you call a screen done

- [ ] Opened the Windows runner's snapshot of it in light and dark, at 100% and 150% scale.
- [ ] The main action is visible without scrolling at the smallest window size.
- [ ] One filled button. No colour unless Jump Master is live.
- [ ] No fact twice. No shortcut twice. No row with one item.
- [ ] No word alone on a last line. No clipped or wrapped label.
- [ ] Every slot filled for every row, or for none.
- [ ] Practice, plans, estimates and unknowns each look like what they are.
- [ ] The words pass section 4 and still say why the thing is worth doing.
- [ ] Keyboard only: every control reachable, focus visible, Esc does what the screen says.
- [ ] Said what could not be verified on a real PC.

## 9. Decisions

**18 December 2026. Paper preview.** The print image uses dark text on
white paper in both palettes so the reviewed page matches the exported
image. Adjust line spacing while keeping the 12-point type size fixed.
The first page remains visible when text spills over. Save stays disabled.

Newest first. Each entry: what was recommended, what was picked, what was rejected and why.

**23 December 2026. The first minute.** The first screen asked for a key before the app had done anything. Picked:
the key stays the one filled button, and under it stands one thing that works with no key, "Sort my Downloads into
folders". The screen's budget goes from 25 to 33 words and from 6 to 7 controls for it. After the key works the heading
says "Ready." once. Rejected: counting the files in Downloads unasked, which would surprise people the wrong way, and
a tour. Not seen on a real PC yet.

**23 December 2026. A quieter workspace.** The page showed 20 commands at once, and its top row wrapped. Picked: notes,
three pages and three commands, with "More" in both places for the rest. Nothing was removed. The first screen no longer
shows Ask and Workspace, unless notes were saved here before. Rejected: a second menu bar, and dropping commands nobody
has said they do not use. Not seen on a real PC yet.

**23 December 2026. Windows as high as what they say.** Lists opened at a fixed height with the button at the foot of an
empty page. Picked: they open as high as their rows, up to the old height, and scroll beyond it (`FitPage.cs`). A list
that grows while it is open makes room once, and never undoes a size the person chose. A long group of files shows its
first four names and "Show all". Rejected: a height that follows every change, which moves buttons under a press.

**23 December 2026. A review that is taller than the screen.** On a laptop at 150% a long step pushed
the buttons off the screen. Picked: the window stops at the work area and its text scrolls; where the
step goes stands directly above the buttons and never scrolls, and while there is more to read a quiet
line there says so. The line keeps its room once shown, so no button moves under a press. Rejected:
holding Allow once back until the text was read, which slows every long review. Not seen on Windows yet.

**22 December 2026. What needs an answer.** Picked: one list in the style of Due this week, opened
by asking. A row is the line of the mail list itself; what could not be read stands above. Rejected:
the model's own words for a row, which cannot be checked, and an answer button. Not seen on a real mailbox yet.
**23 December 2026. What you can ask.** The app had learned a dozen things that no screen named. Picked: the two
examples fit the chosen app and change each day, and a small "See all" beside their heading opens one list. A test
checks that every sentence offered is still taken by its feature. Rejected: a tour, tiles, and more text on the home
screen. Not seen on a real PC yet.

**23 December 2026. Naming files.** Picked: two steps in one window. The person first chooses which files a
model may see, with only the meaningless names chosen for them, and then sees every new name above the old
one before anything changes. The model gives a date, a sender and a few words, and the app makes the name.
Rejected: renaming at once, and sending the whole file. Not seen on a real PC yet.

**23 December 2026. Sorting files.** Picked: the app moves the files itself, after a window that lists each one
under the folder it would go into, with one Undo. Rejected: letting the model drag them in Explorer, which is slow,
costs money and cannot be taken back. Names stay as they are. Not seen on a real PC yet.

**22 December 2026. Due this week on the home screen.** Picked: with a calendar link saved, one
quiet line under the task field, in the place of the second example, so the window keeps its
height; with no link, nothing. When something on the calendar could not be read, the line says
"At least". Rejected: a count alone, which sounds complete when it is not. With nothing due in the
seven days it names the next deadline and its date (23 December). Not seen on a real PC yet.

**22 December 2026. Due this week.** Picked: one list with no headings and no filters. Each row
says the day and the time first, because that is what the list is for, and calls only what the
course calls due "due". The link is pasted and removed in the same window, with no second field in
Settings. Rejected: a heading per day, which says the day twice, and a badge or a colour on what
is due today. Not seen on a real PC yet.

**22 December 2026. A desk at a check for a person.** Picked: two bordered buttons side by side,
Open in my browser and Take over, with the same weight, since a site's terms may not allow the second
and the choice is the person's; Hand back and Close desk as text. One line says that some sites
do not allow automated tools. The table's row names the site and points to the tile. Not seen on
Windows yet.

**22 December 2026. Finished desks.** Seven buttons stood in one row when the desks had ended.
Picked: Open spreadsheet (filled), Create update, and More, a menu like the app's others that
holds Open presentation, Copy results, Combine, Edit last update, New task and Clear list. Clear
list keeps its own button when a plan ended and there are no results. The self-test cannot
picture an open menu.

**22 December 2026. A web search from the task box.** Desks needed a window, three boxes and two
approvals. Picked: a sentence that is surely a search makes Enter ask to search the web, and a line
under the box says so before Enter is pressed, with "Do it on screen instead" beside it. An unsure
one leaves Enter alone and shows a "Search the web" button. Nothing shows otherwise. Rejected: a
permanent search button on home (one more thing to read each time) and asking a model what the
sentence is (it would be sent somewhere before the person agreed). Nobody reads the plan before it
runs, so it is made without opening a page, and a plan with a web address the person did not type
waits to be read.

**19 December 2026. Fields get an edge.** Fields and menus were drawn with `Line`, the rule
colour: in dark look B the paste box was `#221E18` on `#1A1712` with a 1.45 to 1 border, a hole
in the page. Picked: a new token, `Edge`, for the border of the text boxes, the paste box, the
search box, the task field and the dropdowns, at least 3 to 1 against `Ground` and `Raised`
(WCAG 1.4.11) in every look: A `#646C78` / `#84877F` (3.62 and 3.32 / 3.34 and 3.65), B
`#7A705E` / `#8A7F6B` (3.66 and 3.40 / 3.50 and 3.85), C `#7A7A7A` / `#858585` (3.80 and 3.30 /
3.33 and 3.69), dark / light, each on `Ground` then `Raised`. Rules keep `Line`. No shadow or
glow; the focused field still turns `Ink`.

**19 December 2026. One word for stop.** The button that ends Live said "End" on the pill and
the main window, while the running screen said "Stop" and the hint said "Esc twice stops
everything". Picked: "Stop" everywhere a session or a task ends, with "Stop live voice" as the
pill's name and tooltip during Live. Kept: "Stop task" in the review dialog, where it differs
from "Decline", and "Mute". Hands-free keeps its own "End".

**19 December 2026. The pill.** Nad asked for Apple-level polish: "we want to get the job
done and be out of the way". The working bar was 480 wide in the bottom-right corner, where
apps put OK and Save; it teleported when a click fell under it; its filled orange End was
the loudest thing on screen; it did not name the shared app; the idle bar had two voice
buttons and a second line that said "Ready". Picked: while Live or Drive works the companion
is a capsule fitted to its words, centred above the taskbar, that slides to the top centre
and back instead of jumping. End and Stop became quiet outlined buttons; the signal colour
stays on the meter and the dot. The idle bar lost its fact line (unless it says more than
Ready), its unlabelled New task and Open icons, and one of its two voice buttons; the
companion lost its taskbar button. The old rule "Motion: 120 ms for state changes" became
the motion rule in section 3. Rejected: an orb, and an edge glow (it cannot name an app and
has no Stop to click). Given up: the pill's Type instead, Undo and Pause buttons. Typing is
a click on the pill's words; Pause stays on the main window; Undo has no button now.

**18 December 2026. Flight Deck identity.** Rebuilt Look A from a plain checklist form into
an independent desktop-instrument identity informed by five UI benchmarks (Teenage Engineering,
Linear, Things 3, Raycast, and Braun / Dieter Rams) while keeping every rule in sections 1–5:
machined Cockpit Slate dark neutrals (`#0D0F12` / `#16191F` / `#262C35`) and Instrument Chalk
light neutrals (`#F5F5F0` / `#FFFFFF` / `#DADAD0`) with Aviation Signal Amber (`#FF9F10` /
`#C2410C`), all passing WCAG 4.5:1; unified geometric radii (6 / 10 / 14); tactile `Raised`
fills on secondary buttons (`Ui.RoleSecondary`); hairline architectural dividers framing the
top navigation bar, the Live dialogue block above the step log, the Settings sticky header and
footer, the Approval dialog footer, and the Companion telemetry strip; quieter `InkSoft` top
navigation links so the Jump Master mark and Display headline lead; a properly proportioned
32 px Send control in the idle Companion bar; and a semibold state word in the 58 px Live
working bar.

**17 December 2026. The home screen is a product you talk to.** Nad looked at the app and
said it looks ugly: Live, the headline feature, was a four-letter link; two thirds of the
window were empty; a serif heading sat over a sans interface; the fact line read like debug
output. Picked: the mock-up he was shown (four panels). Built: one typeface (Segoe UI
Variable; the serif is gone everywhere); a 34 px heading; Start Live as the one filled
button (54 px, 17 semibold, a microphone glyph) with the talk shortcut, or why Live cannot
start, beside it; a one-line field with an outlined arrow; a Try block whose second line
runs the demo when no Live key is saved; a footer of plain words. The window opens at about
720 x 470. During Live: the state as the heading with a five-bar meter from the real
microphone level, You and Jump Master rows, the steps, End and Mute. The companion while
it works is the mock's 58 px bar with one soft shadow, the only one. The Drive pointer's
ring gets a dark label ("Clicking in Notepad"). Departures from the mock, and why:
WPF has no letter spacing, so the heading is not tightened; the dark signal stays the
picked amber (`#FF9F1A`), not the mock's orange, with dark text on it for contrast; the
status line keeps the signal colour while live (section 5) where the mock is grey; step
rows keep their label column and have no times (the worker sends none); the pointer
stays a ring, since the real pointer is drawn there too, and its label names the app
but not the control (the worker sends no control name). Open companion left the window;
Ctrl + Space and the tray open it.

**17 December 2026. Who it is for.** Nad: "focus on only building for me as a customer so
don't worry about other languages or blind people or deaf people". Picked: one customer,
English, sighted and hearing, on his own Windows 11 PC. Dropped: High Contrast palette,
Narrator work, pointer tolerance settings, risk words and quick commands in other
languages, multilingual speech. Kept because he uses them: a visible keyboard focus
ring, light and dark with the Windows setting.

**17 December 2026. Building the system.** Where the build departs from sections 3 to 6:

- `InkFaint` moved from `#70736B` / `#8B8E85` to `#8A8D84` / `#6F7269`: placeholder text
  was 3.7 and 3.1 to 1. Every text pair now passes 4.5 to 1 in both palettes and all
  three looks (`pc/tests/test_tokens.py`).
- Look B uses warm neutrals (`#F6F1E6` paper, `#2A2318` ink; `#1A1712` and `#F1EADC` dark)
  with the teal pen. Look C uses Windows 11 neutrals and the person's accent colour,
  moved toward `Ink` until it reads at 4.5 to 1; its fallback is `#4CC2FF` / `#005FB8`.
- The shared-window edge is not drawn by the desktop app; the status line names the app.
- The microphone while listening shows a `Line` wash, not a colour: listening is not sharing.
- A demo task is marked "Simulated" once, in the figure slot of its Task row (changed the
  same day from every row after the first render: a fact appears once per screen). The
  worker reports no step times, so no other row has a figure.
- Settings rules: a rule sits only above a row with no border of its own (the check
  boxes); rows holding a bordered field are separated by space, so no rule sits under a border.
- Menu items in a radius-8 menu have no radius of their own, so no radius sits inside one.

**17 December 2026. Direction.** Recommended: Checklist (section 1), with an amber
signal. Rendered beside it for Nad to compare, on the real app with token overrides only:

- A. Checklist, amber signal. Colour appears only when live. Cost: the teal mark goes
  to ink, so the brand colour is given up for a colour with a meaning.
- B. Margin note. Warm paper and ink, serif leads, the existing teal kept as the one
  pen colour for the pointer ring and the live state. Cost: reads softer and less like
  a tool; teal says "brand" more than "live".
- C. Windows native. System fonts only, the person's own Windows accent colour as the
  signal. Cost: recedes the most and has the least identity; the signal changes meaning
  with the person's accent choice.

Picked: A. Nad wrote "let's do board 1" the same day. That is read here as the first of the
three, the recommended one; the reading is ours and he has not confirmed it. B and C stay
in `pc/Theme.cs` as looks, so switching is still a token change.

**17 December 2026. Mode names.** Recommended: "Try it", "Show me", "Do it" for Dry run,
Guide and Background, and "Practice screen" for the simulated screen, because the
current names describe the mechanism and not what the person gets. Picked: not yet. The
interface keeps the current names until Nad picks, since he keeps his own wording.

**17 December 2026. What the first look found** (Windows runner snapshots of 0.3.0):
decorative gradient wave and glowing orb; teal used for six unrelated things (mark,
chip, mode, button, row labels, status dot); a dark main window with a light companion;
default grey scroll bars and check boxes; square fields beside rounded menus; shortcut
hints in four places; "Simulated screen" and "Offline demo" each shown twice; a label
that reads as a field name ("Vision model ID").

**17 December 2026. Settings search.** The header keeps the search field in place when a
match count replaces the section menu. Offline demo and Local commands hide fields they
cannot use. A wheel notch eases to its destination in 120 ms. Fine wheel input follows
each delta directly. Escape clears search first and preserves activity on exit.

**17 December 2026. Fixing a setting.** Save checks every section, including hidden
results. An invalid value brings its field or section back into view. The correction
appears above the action row until the section changes. Keep all other edits in place.

**17 December 2026. First use.** Explain the fixed example in the demo task field.
Local commands offers two requests for inspecting controls. Selecting a suggested
task replaces the draft as one undoable edit. It never sends a task.

**18 December 2026. Companion editing.** Give the input more room next to voice controls.
Shift + Enter adds a line. Empty submissions leave a running task alone. The reply
opens the activity by keyboard or click.

**18 December 2026. Live voice.** Mute clears the meter immediately. Keep the shared view in
the status and show the action the next press will take. The last request returns
when the microphone reopens.

**18 December 2026. Activity and transcripts.** Align both text columns on the same grid.
Give longer labels room to wrap, separate speaker turns and show up to two lines per
turn. The tooltip keeps the full text. Review screenshots use the visible bounds
so a shadow or a long scroll area cannot change the shape of the letters.

**18 December 2026. Waiting for a connection.** Show the actual stage reported by Live. A pending
key check has a Stop check button. Leaving setup stops the check and discards late
answers so they cannot replace a settings edit.

**18 December 2026. Interrupted tasks.** Pausing and stopping appear while the worker
winds down. A resume in another app instance needs a fresh choice, even with a
remembered service. Stay paused and Stop both leave a new draft intact.

**19 December 2026. Fewer settings.** Settings opens with six sections: Model, Live voice,
the two shortcuts, Full access and Updates. The rest keep their defaults behind one quiet
More settings button, closed each time Settings opens. Search, the section menu and a
refused Save still reach every section. A second cut moved the finer choices out of two of
the six. Live voice opens with the service, the key and Speak replies; the pause, the OpenAI
turn choice and the headphones switch are in Live voice timing. Full access opens with Turn
everything on and its report; the five switches are in Full access, one at a time. Both new
sections sit right after their parent in order, behind More settings. Updates lost its
switch: Jump Master checks once a day for everyone, and Check for updates still checks at
once.

**23 December 2026. What was sent.** Picked: a quiet link beside Save report, which opens the pictures
and words of the last task, request by request, as they went. People who will not use such an app name
what it sees as the reason, so it shows the thing itself, not a promise. Rejected: a count or a summary, which
cannot be checked, and keeping it on disk. Not seen on a real PC yet.

**23 December 2026. A table from the screen.** Picked: one sentence in the task box, one question to the
model with the picture and the words a Guide task sends anyway, and a window with Copy table. Each value is
compared with the window's own words, and one that is not there says "check". Moving lists into a
spreadsheet is the job people name most often for such an app. Rejected: letting the model type into the
sheet cell by cell, which is slow and can overwrite, and a card on the home screen. Not tried with a real
page and model yet.

## 10. Windows testing

The development preview passed the desktop self-check and two-window practice check
on Windows 11 at 150% scaling. We also checked the minimum Settings window, focused
Escape, and undo after replacing a short draft. These results apply to the combined
preview. The released installer may behave differently.

The next hands-on pass should cover physical touchpad scrolling, Narrator, larger
text, mixed display scales and a real microphone. Record results separately from
the Windows Server screenshots.
