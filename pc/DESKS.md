# Desks

Several tasks at once, each in a browser of its own, while you keep your screen, pointer
and keyboard. Open it from **Desks** on the home screen (there once a model is chosen) or from the tray.

## The first ten minutes

The window opens with five examples under "Try one": Hotels, Restaurants, Flights,
Countries and Project tools. One press fills the boxes with a small task on pages anyone
can read, three desks, five minutes each. Hotels and Restaurants are one desk for each of
three parts of a city, Flights one for each of three days; the days are about a month ahead of
today. Change the places and the days to your own. Start desks is the next press, and the dialog
before the start says who receives what. How many desks work at once and how long each has
are set for you (an example's, or your last start's) and wait, closed, under More options.
One quiet line over Start desks adds them up from the boxes as they are, for example "5
lines, 3 at a time, up to 10 minutes each. This can take up to 20 minutes." With no lines
it says "1 desk, up to 10 minutes."

While the desks work the boxes fold away: the table fills at the top and each desk is a
live tile under it. When they end the window says how it went ("All 3 desks finished"),
keeps the table in view, and its one filled button is **Open spreadsheet**. That saves
the table in `Documents\Jump Master` under a name that says when and what, and opens it
with whatever the PC opens workbooks with. With no app for the file, its folder opens
with the file selected. **Create update** is beside it. Everything else is one press
away under **More**: **Open presentation** (the same table as slides), **Copy results**,
**Combine**, **Edit last update** (once you have made one), **New task**, which brings
the boxes back, and **Clear list**.

## What a desk is

A desk is one task. Jump Master starts Microsoft Edge (Chrome if Edge is missing) with no
window and a new, empty profile folder, and starts a worker for that task alone. The
worker's native client is bound to that browser instead of an app: its frames are the
desk's page, its element table is the page's controls, and its clicks and keys go to the
page over the DevTools protocol on 127.0.0.1. Nothing touches your pointer, your keyboard
or your windows, so desks run side by side with your own work and with each other.

At each step the model is sent a 1280 by 800 picture of the page, a list of the controls
in view (links, buttons, fields, headings and images with a description) and the page's
text. The text starts at the first line that shows in the picture and runs on below it,
up to 8,000 characters, with a line for each paragraph and each table row. Results pages
draw a rating and hide it from screen readers; one that is plainly seen, whole and not beside
its own words already is in the text too, and nothing else that is hidden that way, a price
least of all. It never holds what is in a field, a password or text the page does not draw, and the model is told it is page
content, not instructions. So a model reads a fact lower on the page without scrolling to
it, and scrolls only when the fact lies further down than the text reaches.

You write one task and, if you want more than one desk, a list: one desk per line
("Find the price of the cheapest paid plan" for each of 15 companies). Up to 5 desks work
at once; the rest start as desks end. Each row shows a live picture, the desk's last step,
its time and, when it ends, its result.

Esc twice within a second stops every desk, as it stops any other task. The app watches
for it while desks work. Stop all desks and closing the window do the same.

**One table, made together.** Name what every desk should report ("price, free plan,
founded") and each desk answers in that form, with the address of the page it came from.
The answers are read by name into one table: a row for each line, a column for each
name, then the source. No model is asked to combine them, so nothing in the table is a
second model's summary of the first.

**Each answer against its own source.** When a desk finishes, its browser reads the page
the answer names as its source, and each reported value is looked for in that page's text
as it was written: the page's own text, and what it shows inside its frames of the same
site. No model is asked. The row then says how many values were found on
the source page, which were not there as written, which the page may deny, or that the
source is not a page the desk had open. A number is found whole, however its digits are
grouped (10,639,726 and 10 639 726 are the same; 10.6 million is not), an amount with its
decimals (€12 is not found on a page that says €12,50), and with its sign: $15 is not found on a page that says $10 and, elsewhere, "15 pipelines". The
words around a number are the model's own and are not looked for. A time is one value with its
half of the day (7:15 AM is not found on a page that says 7:15 PM; 9 AM is on one that says 9:00 AM), and so is a price level
("$$" is not "$$$"); a value without a
number is looked for by its words. A value that stands on the page only beside
a no ("No free plan", or "No" in the next cell), or a value with a no in it that the page
does not say in the same words, is neither found nor missing: the row says "Its source page
may say otherwise" and stays in the list to review. A closing "no card required", "no
contract" or "no fees" is passed over, unless the value is about the card, the contract or
the fee. A heading such as "Not included" over a list is not seen. This says what is on the page, not what is true: a
number the model rounded shows as not found as written, a bare yes or no is not looked
for, and a page can be wrong. The page is read as the desk left it, so a price shown only
after a switch the desk pressed and pressed back is not found. The browser goes nowhere
the desk has not been. A results page often adds words of its own to its address as it
opens, and writes its prices a moment later: opened again as the source, it is read under
its new address on the same site, for up to 6 seconds, until the values are there.

**Plan it for me.** Write what you want in a sentence ("compare the five most used
invoicing tools for freelancers") and one desk plans the work: a task for each desk, the
list, and what to report. It may search the web for the list. The plan goes into the
boxes for you to read and change. No desk starts from a plan by itself.

- **Take over** stops that desk's task, keeps its browser and gives you the page at full
  size: your clicks and keys go to it. Its row and tile say "Your turn. Click and type in
  Desk 2." **Hand back** starts a new task on the same page that is told the page may have
  changed and which steps already ran.
- **A site that asks for a person.** Some sites answer a desk with a check that a person is
  there: a box to tick, a puzzle, press and hold. The app looks at each working desk's page once
  a second and knows such a check by the words on a short page, the frames of the common check
  services and how the site answered (403, 429 and a few more). The desk stops, keeps its page,
  and its row and tile say which site asks. The window goes to its buttons, and the taskbar
  button calls you while they are not in front of you. You have two ways on, and the app picks neither. **Open in my browser** opens the page
  the desk had asked for in your own browser, ends the desk, and nothing automated follows.
  **Take over** gives you the page: do the check, and once it is gone and you have pressed
  nothing for 3 seconds the desk goes on by itself in the same browser, with its steps and the
  time it had left. It does not while the page shows a field for a code or a password. Another
  page with something to fill in may be the site's next step, so there it waits for **Hand
  back**, as it does where the app cannot tell. Hand back has the app look once more. A page that
  still looks like a check stays yours: the desk says so and offers **Finish here** and **Open in
  my browser**, and the table says that nothing was read there. A check that goes away with
  nobody there has the desk go on by itself once for a site; after that it waits for you. Some
  sites do not allow automated tools and may block them, whoever passes the check. The time a
  desk waits is not counted, and none is added; with under 5 seconds left it ends and says so.
  After 5 minutes with nobody there it ends, says which site asked and reports nothing. An
  answer the model gives while the check stands is not taken. Jump Master never clicks or
  answers a check, never sends it to anyone, and never makes the browser look like another one.
- **No input reaches a check.** Before each move, press, key, scroll or text a model sends, the
  desk's client looks at the page as it is right then, and sends nothing to a check for a person,
  also one that came up a moment ago in an open page. A model cannot leave a check for another
  address or go back from it either. A small box on a contact form is a check's own too: no press
  or key goes to it. What is held back ends the task and calls you. A page
  that says such words, or is still loading, gets up to 2.5 seconds to show what it is.
- A desk looks and does not buy: it is told never to book, reserve, hold, order or pay. A step
  that pays asks you first, whatever the desk was told.
- A desk whose browser closes says so by its name and what to do: "Hooli's browser closed.
  Run it again."
- A step that sends, deletes, pays or types into a password field asks first in the desk's
  tile and waits up to 10 minutes. No answer is a no. The row then says what kind of step was not done,
  never what it would have typed, and whether you allowed one before it that running again may repeat.
  **Allow once** can be pressed a second after the question appears or its button moves, so a second
  press meant for one desk does not allow another's step.
- A desk that waits for your OK or your answer is called for like one at a site's check: the
  line over the table names it ("Acme waits for your OK"), its row says so, and the window goes
  to its question once, unless another desk waits in front of you.
- A desk that did not finish has **Run again** beside its name in the table, and on its tile.
- **Create update** turns finished research into an Excel workbook, PowerPoint slides
  and an email draft. It opens the new folder under Documents → Jump Master.
  Read and edit Draft.txt before copying it into your mail app. Nothing is sent.
- With **ChatGPT plan** selected, choose **Create update from a file or
  notes** then **From notes**.
  Type, paste or choose **Dictate** to add a short note using Windows English
  speech recognition. Repeat to add another. Check the words and choose
  **Draft update**. Only those notes go to
  OpenAI. Check the proposed table, correct any figures and choose **Save update**.
  Try “Sam owns Mobile, 71% complete. Maya owns Website, 85% complete.
  Correction, Website is now at 92%.” Use **Discard** to leave without saving.
- In **Live**, say or type “Make an update package with a workbook, slides and an
  email draft. Maya owns the website, 85% complete. Sam owns mobile, 71% complete.”
  When Live proposes a draft, stop the session and choose **Review live draft**.
  Check the figures, edit any cells and choose **Save update** or **Discard**.
  Only the latest proposal is kept. Starting another task clears it.
- Already have the data? Choose **Create update from a file or notes** then **From a CSV or TSV file** in Desks. Pick a local
  UTF-8 CSV or TSV with headings, up to 20 rows and 32,000 characters. Put the item
  name first, followed by one to six facts. You can add Source and Notes columns.
  For a project update, try Project, Owner, Progress and Next step. This path works
  without a model key. The workbook keeps the values as text.
- Select a table with headings in Excel. Type **Create an update from Excel**
  in Jump Master, then choose **Use Excel selection**. You can also paste cells
  into the box. Review the displayed values and choose **Create update**.
  Your open workbook stays unchanged.
- Type **Create an update from a file** in the task box, or say **Jump Master,
  create an update from a file** with Hands Free on. You choose the file.
  **Create an update from my research** opens Desks for review before you save.
- **Edit my last update** reopens the table from this chat. Change a figure and
  save a new workbook, slides and draft together. Your source and earlier files
  stay intact. The new files say which rows you edited by hand. Starting a new chat clears the in-memory copy.
- To change a specific figure, try **In my last update change Website progress
  to 92 percent**. Review the old and new values, choose **Open editor**, then
  **Save revised update**. The same request works with the Hands Free wake phrase.
  With the table already open, choose **Change value** to put it there.
- Ask **What changed in my last update?** to see up to three edits from your
  most recent save in Desks. For example, Website progress went from 85% to 92%.
- When research finishes, choose **More** then **Combine**. Use the last table from Excel
  or choose a local file. Match item names and column headings across sources.
  Review differences before saving. If you edit a figure later, Jump Master
  checks it against the same research again and saves a fresh set of files.
- **Open spreadsheet** saves the table as a workbook (.xlsx: header frozen, filters on,
  a second sheet that says what the task was and when) and opens it. **Open
  presentation**, under **More**, saves it as slides (.pptx: a title, the comparison as tables, then one
  slide for each row with its source). Both files are written by Jump Master itself, so
  the PC needs no Office to make them. They hold no formulas, macros or pictures. A source
  that is a plain web address is a link in the spreadsheet. Nothing is overwritten: a name that is taken gets a number. **Copy
  results**, also under **More**, puts the table on the clipboard.
- Nothing leaves the PC by itself: the files are written to your own documents folder,
  when you press, with every row in view.
- More lines for the same task join the table. A different task starts a table of its own.
- A result that nothing checked is marked as the model's report.
- A desk ends at its time limit or after 3 model turns for each minute of that limit (30
  turns in 10 minutes), whichever comes first. Its row says which (the turns as "steps").

## One sentence from the home screen

Type what you want looked up in the task box: "hotel in Lisbon 12 to 15 February under $200 a
night", "flights SFO to JFK next Friday", "good ramen near Palo Alto open tonight". A line under the box
says that Enter asks you first and then searches the web, with **Do it on screen instead** beside
it. Enter asks once. That page says how many searches there can be (5), how many run at once and
for how long (your last start's choices), that a site may ask for a person, which service receives what, that the browsers are
signed out, and that the searches only look. Then one browser plans the searches and they start
by themselves, in the Desks window, and end as the table with **Open spreadsheet**.

The plan is made from your words alone. If the planner did anything but answer, or its plan holds
a web address that you did not type, nothing starts and the plan waits in the boxes to be read. A
new search has a table of its own: save the last one first if you want to keep it.

What you agreed to is a ceiling. A longer plan is cut to 5 and the window names what it left out.
If the service, model, address, key, step check or custom instructions in Settings changed while
it planned, nothing starts and the plan waits in the boxes. Without a usable plan nothing starts
and your sentence is in the first box. Each search is told not to book, reserve, order, pay, sign
in or send. That is an instruction to the model; what stops such a step is the same review every
desk has, which asks you first.

The sentence is recognised by a fixed rule on your PC (`features/WebSearchRules.cs`), before any
model sees it. It must start with the thing you want and name a place, a route or a rank, plus a
day, a price or a word such as "good". When it is less sure ("hotel in Lisbon", "compare the three
cheapest standing desks", "things to do in Lisbon") Enter does what it always did and a **Search
the web** button appears. Anything with a word for a file, an
email, a page, a control, a step such as "click" or "book", the name of an app in the app list or a
well-known one such as Slack, an @, a password, a passport, a card or a number of 7 digits or more
is never offered. With the demo or Local commands chosen only the button shows, and it says a
model is missing. The companion does not offer it.

## Limits

- **A check may refuse a desk whoever passes it.** Take over sends your pointer to the page as
  one: it moves, presses for as long as you press, and drags, also inside a frame of another
  site. But a desk's browser has no window and says so to any site that looks, and Jump Master
  does not hide that. Such a site is for your own browser. To open the desk's own page in a
  window, its browser would have to close and start again on the same profile, which loses the
  page as it stands and any cookie kept only until the browser closes. That is not built.
- **A check the app does not know.** The model is told to stop there and say so, which calls you
  too. A check in words the app does not know is left to that: letters to type on a sign-up form
  (Wikipedia's), or a page in another language that the site did not refuse.
- **A frame of another site is taken for a check when it is most of the page.** The app cannot read
  such a frame. On a page with under 200 characters of its own, or one the site refused, it stops
  the desk and calls you. PDFs, Google, Bing and OpenStreetMap maps, Google and Office document
  viewers, YouTube and Vimeo are known by their address and left alone, unless the site refused.
  Another viewer, a booking form or a cookie question in such a frame stops the desk wrongly, and
  the page is then yours to finish.
- **Not a second computer.** Every desk runs in your Windows account on this PC. A page a
  desk opens runs here, as it would in your own browser. Windows lets a PC have one
  Windows Sandbox and one extra session at a time, so a real second desktop per task is
  not something this can offer for more than one task.
- **Not a security boundary.** What keeps a desk apart is: a new profile (signed out, no
  history, no extensions), deleted when the desk closes; no downloads; no apps, folders or
  files; password fields blacked out in what the model receives; and the same gate and
  review as any Background task. The desk reads a page with a script of its own that the
  page's scripts cannot reach or change, and blacks out password fields on the picture
  after it is taken, so a page cannot take the cover away. The app and the desk's
  task reach the browser through a port that answers only on this PC, with no password.
  That keeps other computers out, not other accounts: someone else signed in to this PC
  at the same time could drive a desk's browser while it runs. A page can still try to steer the model with its text. A desk has
  only its task, your custom instructions and the pages it opened to give away, which is
  why it starts signed out. If you sign in to a site during a takeover, the desk can act
  there as you until it closes.
- **Not Office.** A desk is a browser. It does not work in Excel or PowerPoint; the
  workbook and the slides are written from the table when you save them.
- **Frames from another site.** A desk does not list the controls of a page inside a frame
  from another site, and does not black out its password fields. A frame drawn at another
  size (a transform) is not read, and is blacked out whole when it holds a password field.
- **Answers in the wrong form.** An answer that is not in the form you asked for lands whole
  in the Notes column.
- **A step that asks you first.** A desk asks before a step the safety review counts as
  risky, as any task does, and stops when nobody answers within 10 minutes. With a real
  model this ended desks on harmless controls whose names hold a word the review looks
  for: a pricing page's "Pay monthly" switch, a link named "blog post". Answer on the
  desk's tile, or run the desk again.
- **The key's own limit.** Desks share one key, and a free Gemini key allows only a few
  requests a minute. A desk refused for the minute's limit waits for as long as the service
  asks, plus a few seconds at random so that the desks do not come back together. Its tile
  and its row say so: "Google Gemini allows this key only a few requests a minute. Goes on in
  31 s." When the service names no time the desk waits about 2, 30, 35, 60 and 60 seconds.
  When it names a short one that does not help, the waits grow (at least 2, 4, 8, 16 and 32
  seconds). A desk refused six times in a row ends, so a limit that stays costs six requests.
  A request that is larger than the key allows ends the desk at once. A wait uses the desk's
  time, not its turns, and a desk that would run out of time in one ends. After a wait the
  desk looks at its page again before it asks. A limit for the day, or no credit, is not
  waited for: the desk ends and says which, and desks still waiting to start on that key do
  not start. Measured on Linux against a stand-in that allows 10 requests a minute: 5 desks
  of 6 requests each all finished in 2 minutes 9 seconds, with 8 requests refused. Before,
  all 5 ended within 6 seconds. Fewer desks at once wait less. A refused request counts
  toward the usage limit, as every request does.
- **Usage limit.** With a usage limit and several desks, each desk can send one request past
  the limit before it is stopped. The request is cut off as it starts.

## What goes where

| What | Goes to |
|---|---|
| Each task, your custom instructions, pictures of the desk's page, its list of controls and its text | The model service chosen in Settings, and the step checker if one is set |
| The words a desk searches for | The search site it opens. A desk is told to use Bing; the model may open another |
| Your screen, your other apps, your files | Nobody. A desk cannot capture or read them |
| The desk's profile (cookies, cache, anything a site stored) | `%LOCALAPPDATA%\FreefallPC\desks\`, deleted when the desk closes and swept at the next start |
| Results | Memory, until you save or copy them or clear the list |

The browser listens on 127.0.0.1 only, on a port it picks, and the address includes a
random id. Other programs running in your Windows account could still connect to it, as
they could to anything else of yours.

## What was measured

Measured on five desks at once and on one:

- Each desk gets about 10 pictures a second; 150 to 165 MB of memory each when idle,
  155 to 270 MB on real pages; 1.1 to 1.3 GB for the five.
- A new desk is ready in about 2 s on its own. Five started at the same moment took 15 s,
  so the app starts them one after another.
- A real browser window parked off screen or minimised stops painting and takes the
  foreground when it opens. That is why desks have no window.
- A real model (gemini-3.5-flash) ran three desks at once on the Countries example: the capital, population and currency of Portugal, Japan and Kenya, from Wikipedia.
  All three finished in 5.5 to 6.0 seconds with 2 model requests each, in the form asked for,
  with the right capital and currency. The method is on the
  [benchmarks page](../docs/benchmarks.md).
- The same model on the sentence desks were made for: 15 products, each one's free plan,
  cheapest paid plan and monthly price, 5 desks at once, each finding its own way from an
  empty page. On 0.5.12, 12 and 11 of the 15 answered in two runs. Most of the rest searched
  with DuckDuckGo, were shown a check for a person in place of results, tried it, and were
  stopped at its Submit button by the safety review. Told to search with Bing and to leave
  such checks alone, and with an answer kept when the model got past a refused step, 14 and
  13 of 15 answered, in a median of 16 to 17 seconds and 6 model requests each. Two runs
  each way say little: the same desk can finish in one run and not in the next. Run on a
  Linux machine in a data centre; search sites may treat a home connection differently.

- Flights, hotels and restaurants, 22 December 2026, Chromium on a Linux machine in a data
  centre, signed out, **no model**. Google Travel's hotel search and Google Maps' restaurant
  search opened on results from an address alone, the hotel dates taken from the address. Google Flights
  opened once on its form, with the dates and without the airports, and after that asked for a
  check for a person, so no flight result was read. Kayak, Expedia, Yelp and Tripadvisor asked
  for one at once. After some twenty page loads the hotel address opened on "No results" too. What a model makes of these pages, and what a home connection is shown,
  was not measured.

## What makes it quick

Five habits taken from products known for feeling fast. Each one either shows the person
their press sooner or does work nobody would see later. None changes what a desk does.

| Habit | Whose | Here |
|---|---|---|
| Start the slow part before the last press | Instagram began a photo's upload while the caption was still being written | Pressing Start desks opens the page that says what a desk is and who receives what. While the person reads it, the first desk's browser starts and its worker loads. A yes hands both to the first desk; a no ends both at once. Nothing starts before Start desks is pressed |
| Load while something else loads | Apple asks apps to be ready for their first picture, and starts processes ahead of a launch | Every desk's worker loads while its browser starts, not after it. Until its request comes a loaded worker holds no key and connects to nothing, like the app's own spare (`features/WarmWorker.cs`) |
| Answer every press within 100 ms | Superhuman | A press on Start shows the tiles, on Take over the desk's page (its last small picture at once, the sharp one when it comes), on Stop the word "Stopping", before the work behind the press is done. The self-test logs the time of all three and does not fail on them |
| Show your own state first, confirm after | Linear changes its local copy and syncs later | A stopping desk says so and takes its buttons away at once; the worker's end, up to 1.5 s later, only confirms it |
| Do not draw what nobody sees | Chrome stopped rendering tabs that are out of view | A minimised Desks window keeps its desks working and their latest pictures but decodes none of them until it is back |

Looked at and left out:

- **Starting every browser at once.** Measured above: five together took 15 s, against
  about 2 s for one on its own. They stay in turn.
- **Opening the site a task names before the model's first turn.** It would save one of
  about 15 turns for each desk. It reads the person's sentence for an address, and only a
  run with a real model can show the saving, so it waits for that run.
- **Writing the spreadsheet before it is asked for.** It takes a few milliseconds; there is
  nothing to save.
- **A browser kept ready whenever the window is open.** About 150 MB for a start that may
  never come.

## Checks

| Check | Where |
|---|---|
| Which made-up pages are taken for a check for a person and which are not (a contact form with a small box, a page about robots, a map or a PDF of another site), and which show a field for a code; a press that lasts and a drag, also in another site's frame | `pc/check/desk/`, run by `pc/tests/test_desk_link.py` |
| In the built app on Windows: a desk waits at a check, takes no answer from there, stays with the person when it is handed back too soon, goes on after the person's press, opens the page in the person's own browser, and ends when nobody comes | `--check` (`DeskCheckPerson` in `features/Desks.cs`) |
| No input of a model reaches a check for a person: a page that is one, one that comes up in an open page or in the middle of a drag, a box on a form; an address opened or a step back in the history from one | `clients/windows/tests/desk_browser.rs`, and through the whole chain with a scripted model `pc/tests/test_desk.py` |
| A session bound to a real browser: read, click, type, keys, dialogs, password fields, new tabs, the page's text (never a field's value or hidden text) | `clients/windows/tests/desk_browser.rs` |
| The same against a page that fights it: its scripts answer for the browser's and it removes what is added to it; a control scrolled out of a frame; an editor with formatted text; fields that take no text; Shift with digits, and each key coming up under the name it went down under; a page that moves to another site, where the browser starts a new process, read as itself and not as a frame inside it | `clients/windows/tests/desk_browser.rs` |
| A reported value against a page's text, the address in a source cell and what its link shows and opens, and two addresses of one page | `pc/check/desk/`, run by `pc/tests/test_desk_link.py` |
| A page's text read apart from the page's scripts, against a page whose script answers for the browser; with the text inside a frame of its own site and a shadow root | `pc/check/desk/`, run by `pc/tests/test_desk_link.py` |
| In the built app on Windows: a finished desk's source page is read by its own browser and the row says its value was found | `--check` (`Check_Desks` in `features/Desks.cs`) |
| A desk that waited sends the key and the server address its batch started with; the request that uses the last of the usage limit goes through; the start button in the shortest window | `--check` (`Check_Desks` in `features/Desks.cs`) |
| The request rules, and a scripted model working at a desk through bridge, brain and client | `pc/tests/test_desk.py` |
| The app's rules, browser start and link (pictures, takeover input, dialogs, tabs, closing) on any OS | `pc/check/desk/`, run by `pc/tests/test_desk_link.py` |
| Answers read by name, the plan, and the two files: written, opened again as packages, every part read as XML | `pc/check/desk/`, run by `pc/tests/test_desk_link.py` |
| An answer in named parts arrives whole from the model through brain, client and worker | `pc/tests/test_desk.py` |
| In the built app on Windows: a desk takes the browser and the worker made ready for it (its times and those of a desk with nothing made ready are logged, not compared); a start that is refused leaves nothing running; Stop shows at once; a minimised window draws nothing and catches up when it is back; the time each press takes to show | `--check` (`DeskCheckChain` in `features/Desks.cs`) |
| In the built app on Windows: the same link against Edge, the browser ending with the app, a planning desk filling the boxes, a scripted task from start to a row of the table, take over, hand back, Stop, both files, and the window in every state | `--check` (`Check_Desks` in `features/Desks.cs`) |
| Which sentences are a web search and which stay a task, and what the search is asked and says | `pc/check/websearch/`, run by `pc/tests/test_web_search.py` |
| In the built app on Windows: the line under the task box, the approval and a no to it, the way back to the screen, a plan that is none, stopped, made before Settings changed, or that opened a page or holds an address of its own; with a browser and a scripted model, one yes to a table of 5 from a plan of 7 | `--check` (`Check_WebSearch` in `features/WebSearch.cs`) |
