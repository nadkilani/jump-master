# How Jump Master is measured

This page holds the method and the conditions behind the numbers in the [README](../README.md#how-fast-it-is). The scorecard for each release is at the top of the [release notes](../pc/RELEASE_NOTES.md), and the drivers and raw results are on the [`bench/live`](https://github.com/nadkilani/jump-master/tree/bench/live) branch.

## Live timing

We timed our Live code against the real Gemini Live service on 17 December 2026. The test ran on a cloud machine with a simulated screen. It played a recorded spoken request and measured from the end of the speech to the finished click.

| Request | Median time | Runs |
|---|---|---|
| "Click Press me" | 0.83 seconds | 30, the right control every time |
| Type a word, then click a button | 1.05 to 1.09 seconds | included in the 30 |
| The same click when the app gives no list of its controls | 2.1 to 2.2 seconds | included in the 30 |

Jump Master sends the model a short numbered list of what is on screen alongside the picture. The model answers with a number and Jump Master presses that control at once. Without the list, a second model has to find the control in the picture, and that costs about one more second.

We ran the same kind of test against OpenAI Realtime (`gpt-realtime-2.1`) on 19 December 2026, also on a cloud machine with a simulated screen. "Click Export as PDF" reached the right button in 0.92 to 1.01 seconds in five runs. On the 30 spoken tasks of our scorecard, run twice each, it got 58 of 60 right. In one of the two misses the safety check declined a Send, and the model then pressed Enter and said the message was sent. In the app the safety check reads Enter as a press of whatever has focus, but we have not tried that case with OpenAI on a real mail window. We have not run OpenAI Realtime by hand on a Windows PC.

Starting is quick too. On GitHub's Windows test machine, with a stand-in for the Live service, Live was on 30 milliseconds after the press and the first picture of the screen reached the model at 82 milliseconds (medians of 5 runs, 17 December 2026). Jump Master keeps a worker loaded in the background to get that. Without it the same start took 375 and 428 milliseconds. Connecting to the real Gemini service added about 0.35 seconds in our cloud test.

We also ran Live's acting path against real apps on GitHub's Windows test machine on 17 December 2026. A script stood in for the model, and everything after the model was real: the screen list, the pointer and the keyboard.

| App | What it did | Time |
|---|---|---|
| Google Chrome, a local web page | Clicked a button on the page after the model asked | 21 milliseconds |
| Google Chrome | The screen list showed the result of that click | 0.14 seconds later |
| Microsoft Edge, the same page | Clicked the button | 19 milliseconds |
| Firefox, the same page | Clicked the button | 21 milliseconds |
| Firefox | The screen list showed the result of that click | 4.6 seconds later |
| Notepad | Opened it by name | 0.50 seconds |
| File Explorer | Clicked a file in a folder | 28 milliseconds |
| Paint | Clicked a toolbar button | 31 milliseconds |
| Run dialog | Typed a path into the box | 0.22 seconds |

In all three browsers the page's button, text box and tick box appeared in the screen list, so the model can press them by number. Each row is one run.

An app that starts for the first time on a fresh machine takes longer to show up in the list. On the test machine File Explorer's files were listed 4 to 13 seconds after its first folder opened, and the Settings menu after 2 to 6 seconds. The second time, File Explorer took 0.7 seconds, Settings 1.3 seconds and Paint 0.4 seconds. Until a window is listed the model has only the picture to go on. Firefox was also slow to report changes.

We then gave those real screen lists to the real Gemini Live model with spoken requests such as "click Submit" and "tick the box". It chose the right control in 50 of 55 tries, and its first action came 0.70 to 0.99 seconds after the speech ended. The five misses were one request, "open the link" on a browser page, where it chose the address bar or one of the browser's own buttons every time.

Since 18 December 2026 every release is scored on the same 30 short spoken requests, ten tries each, against the real Gemini Live service. Version 0.5.6 got 269 of 300 right. Version 0.5.7 got 295 of 300, the 0.5.8 pre-release got 296 and version 0.5.9 got 291. Version 0.5.13 got 297 of 300 on 19 December 2026, with a median of 0.89 seconds from the end of speech to the first action. Version 0.5.15 got 296 of 300 the same day with a median of 0.70 seconds. Later that day the code of version 0.5.17 got 294 of 300 with a median of 0.68 seconds, next to 300 of 300 for 0.5.15 in a pass run two hours earlier, so the score moves by a few tries between passes on the same code. In that version the Gemini Live model reads the screen as a list of its controls and gets the picture only when the list is empty. On 0.5.12, OpenAI Realtime got 58 of 60 on all 30 tasks at two tries each. Against 0.5.9, "open Windows Update" went from 8 of 10 to 10 and "no, the other one" from 6 of 10 to 10. The screen in this test is simulated from lists saved from real apps, so it measures what the model chooses and how fast, and it does not measure a real PC. The full table is at the top of the [release scorecard](../pc/RELEASE_NOTES.md).

Nobody has timed the whole chain, from a voice to a click, on a real Windows PC yet. The driver and the raw results for the Gemini test are on the [`bench/live`](https://github.com/nadkilani/jump-master/tree/bench/live) branch.

## Reacting to the screen, and longer jobs

OpenAI describes two tests in its [Skydive announcement](https://openai.com/index/meet-skydive/). The first measures how quickly the model clicks after new information appears on screen: OpenAI says Skydive is 17 to 26 times faster at it than its earlier computer use, and gives no times. The second is OSWorld 2.1, 108 long jobs on Ubuntu machines, where it says Skydive took about 2 minutes a job against 11.

On 19 December 2026 we ran our own version of each on the simulated screen of the Live scorecard, against the real Gemini Live service (`gemini-live-1`). These are our tests, not OpenAI's, and they do not compare the two products. The screen is simulated and answers at once, and the jobs are much shorter than OSWorld's. The code under test is version 0.5.15 plus six changes that are not in a release yet. Version 0.5.16, released the same day, has the same Live code as 0.5.15.

### A change on screen to the click

The request is spoken first. A button the request could not name then appears a few seconds later, and we time from the moment it appears to the click on it.

| Request | Version 0.5.15 | With the changes | Median from the change to the click |
|---|---|---|---|
| "Click Continue as soon as the status says Ready" | 10 of 10 | 10 of 10 | 0.02 seconds |
| "Click whatever new button shows up next" | 0 of 16 | 10 of 10 | 0.30 seconds |
| "Click each new button as soon as it appears", five buttons one after another | 0 of 8 | 10 of 10, all 50 buttons | 0.43 seconds |

Over the 60 clicks of the last two rows the median was 0.40 seconds, and 9 in 10 came within 0.8 seconds. The slowest took 2.9 seconds.

A change the request names costs 0.02 seconds because the act itself waits for that name and clicks, with no model in between. That worked in 0.5.15. A change nobody can name has to go back to the model, and that round trip is the 0.3 to 0.4 seconds. Version 0.5.15 never clicked these: the model has a turn only when the user speaks, and it had no way to wait for something without a name. The change adds one line an act can hold, `wait change 30`, which returns the new lines of the screen list as soon as the list changes.

### Five longer jobs

These are the five kinds of job listed under "Comparing with Skydive" in the [Windows sprint notes](windows-sprint.md), each as one spoken request, ten tries each. A try passes only when the end state is exactly right. The time is from the end of the speech to the last action.

| Job | Before the fixes | After | Median time, passed tries |
|---|---|---|---|
| Fill in a nine-part form from a record beside it, then save | 9 of 10 | 10 of 10 | 3.7 seconds |
| Make three corrections in a table from a note, then save | 0 of 10 | 10 of 10 | 1.7 seconds |
| Turn on a setting three pages deep and change a second one | 4 of 10 | 9 of 10 | 3.6 seconds |
| Write a message; the Send is held for approval and declined | 10 of 10 | 10 of 10 | 4.1 seconds |
| Fill in a form that a "Connection lost" dialog interrupts | 4 of 10 | 7 of 10 | 3.8 seconds |
| All five | 27 of 50 | 46 of 50 | 3.6 seconds |

"Before" is 0.5.15 with only `wait change` added. What the misses came from, and what changed:

- A click was refused as a repeat when a different control sat where an earlier click had landed. Settings, System and Display are rows at the same place on three pages. A click there is now a repeat only while the same control is there.
- Text in the screen list was cut at 60 characters, so the third correction in the note was never seen. Text and field values are now listed up to 240 characters, and a cut is marked.
- A dialog swallowed typed text while every line still reported "ok", and the model saved a half-empty form. An act now says which typed text is not in its field when something new came up during the act.
- A form sent as two acts at once had its first act refused for being over the 12-line limit, and the second act ran anyway. An act written in the same turn as a refused one is now dropped too.
- `click "Portugal"` right after the click that opened the menu matched the text "Country: Portugal" from before the menu opened. A name is now looked up on the screen as it is once earlier lines of the same act have run.

The four misses left: in three, the model skipped one field or the menu when it resumed after the dialog, and in one, a click by number was refused as a repeat after the same number had named another control on an earlier page.

### The 30 short requests on the same code

The same code got 294 of 300 on the 30 short requests, with a median of 0.68 seconds to the first action. Version 0.5.15 got 300 of 300 at 0.68 seconds earlier the same day. Three of the six misses were on one request, "open the beta notes file", where the model acted a second time. That request varies during a day on the same code: run side by side at the same moment later that evening, 0.5.15 got 17 of 20 on it and the new code 19 of 20.

### What this does not show

- A real PC. The screen is simulated from lists saved from real apps, it answers at once, and nothing here was run on Windows.
- OSWorld. We have not run it: its task files need an approved account, and its Ubuntu machines need a host that can run them.
- OpenAI Realtime. These runs were on Gemini Live only.
- A comparison with Skydive. OpenAI published ratios against its own earlier product, not times.

The new cells, the recordings and the raw runs are in [round 20](https://github.com/nadkilani/jump-master/tree/bench/live/benchmarks/live-gemini/round20) on the `bench/live` branch.
