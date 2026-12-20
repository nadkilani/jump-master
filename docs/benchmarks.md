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
