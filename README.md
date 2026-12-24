# Jump Master

### Talk to your PC. It does the clicking.

[**Download for Windows 11**](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/JumpMaster-Setup-x64.msi) · [Portable ZIP](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/JumpMaster-Portable-x64.zip) · [Checksums](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/SHA256SUMS.txt) · [Release notes](https://github.com/nadkilani/jump-master/releases/tag/v0.5.36) · [Website](https://nadkilani.github.io/jump-master/) · [User guide](pc/README.md)

Free, open-source AI assistant and voice control for Windows 11. The app is not signed yet, so Windows warns the first time: [what you will see](pc/README.md#the-windows-warning). Hosted models may charge for use.

![Jump Master listening after typing a shopping list in Notepad](docs/assets/site-live.png)

## Just ask

| Say or type | What you get |
|---|---|
| “Sort my Downloads into folders” | Every move shown first. One press puts it all back. No key needed. |
| “Find the PDF I downloaded yesterday” | The files that fit, by name, day or the words inside. No key needed. |
| “Fill in this form from my CV” | A value for each field. You check them and send the form yourself. |
| “Put this list in a spreadsheet” | Hotels, prices or people, from the page into Excel. |
| “Add these dates to my calendar” | Flights, bookings and deadlines, each with a button. |
| “Find hotels in Lisbon under $200 a night” | Up to five sites at once in [Desks](pc/DESKS.md), and one table. |
| “Walk me through making a chart” | One step at a time, marked on your screen. |

Or press **Start Live** and talk. [Set up Live voice](pc/README.md#live-voice).

## You have the last word

Jump Master asks before it sends, pays or deletes. **Esc** twice stops everything. After a typed task, **What was sent** shows the pictures and words that went out.

| Mode | What it does |
|---|---|
| **Drive** | Uses the real pointer and keyboard. |
| **Background** | Works inside one app while your mouse stays yours. |
| **Guide** | Points and explains. Touches nothing. |
| **Dry run** | Plans the steps. Touches nothing. |

---

## Choose a model

| Use case | Provider | Network & cost |
|---|---|---|
| **Live voice + screen** | Gemini Live or OpenAI Realtime | Free daily Gemini tier (not in Europe or the UK) or pay-as-you-go API key |
| **Typed desktop tasks & Desks** | OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, Vercel AI Gateway, ChatGPT plan (Codex CLI), or any OpenAI-compatible server | Your API key or existing plan |
| **Local vision** | Ollama or LM Studio (`localhost`) | Runs on your PC |
| **Local commands** | Windows UI Automation | No key needed. [Try Excel and Word](docs/windows/office-demo.md) |
| **Practice** | Offline demo | Simulated screen, no key or network |

---

## Quickstart

1. Compare the download with its [SHA-256 checksum](https://github.com/nadkilani/jump-master/releases/download/v0.5.36/SHA256SUMS.txt). Run the installer or extract the ZIP and open `JumpMaster.exe`.
2. Choose **Get a free key** for Gemini, or **Use another service** to try Local commands without a key.
3. For voice control, choose an app with no private information, click **Start Live** and review what you’re sharing. Try “Type hello” in Notepad. Press **Esc** twice to stop.

<details>
<summary>Verify SHA-256 checksum before running</summary>

In PowerShell, run the command for the file you downloaded. Compare the hash with the matching line in `SHA256SUMS.txt`. If they differ, don’t run the file.

```powershell
Get-FileHash -Algorithm SHA256 .\JumpMaster-Setup-x64.msi
Get-FileHash -Algorithm SHA256 .\JumpMaster-Portable-x64.zip
```

</details>

---

## How fast it is

With recorded speech and a simulated screen, Gemini Live chose the right action in 294 of 300 trials on version 0.5.17. The median time from the end of speech to the first action was 0.68 seconds. [See the measurements and Windows tests](docs/benchmarks.md).

## Jump Master vs OpenAI Skydive

Jump Master is an independent Windows app. You choose a model for Live voice, run local commands without a key or send several browser Desks to work in parallel. [Compare Jump Master, Skydive and Cowork](https://nadkilani.github.io/jump-master/openai-skydive-alternative-windows/).

## Privacy and safety

- **Choose what you share.** A hosted model can receive your task, screen images and controls. Live also shares microphone audio. Keep sensitive content out of view.
- **Password fields.** Jump Master masks fields marked as passwords and pauses screen sharing if it can’t verify their locations. Other secrets can remain visible. [Choose apps to hide](pc/README.md#hidden-apps-and-password-fields).
- **Review a step.** Check the app and destination before approving a sensitive action. You can decline or stop the task.
- **Keys and logs.** Windows encrypts saved keys for your account. The local test log is off by default.


## Architecture & documentation

Jump Master pairs a native **C# / WPF** Flight Deck interface ([`pc/`](pc)) with a **Python** agent worker ([`src/freefall/`](src/freefall)) and a **Rust** Windows UI Automation & DevTools client ([`clients/windows/`](clients/windows)) communicating over authenticated loopback.

- [**Full User Guide**](pc/README.md) — every mode, shortcut, routine, MCP integration, and Workspace preview
- [**Desks Guide**](pc/DESKS.md) — parallel browser automation and `.xlsx` / `.pptx` export
- [**Benchmarks**](docs/benchmarks.md) — latency and accuracy methodology
- [**Architecture**](pc/ARCHITECTURE.md) · [**Flight Deck Design System**](pc/DESIGN.md) · [**Build from Source**](pc/README.md#developer-rebuild)
- [**Report a Bug**](https://github.com/nadkilani/jump-master/issues/new) — attach a packed Test log (omit keys and private screenshots)

Built on [Freefall](https://github.com/walidboulanouar/freefall/tree/4ddb9ab5ba59b7576f63ae4d8a7423344bd25bee) ([upstream docs](README.upstream.md)). MIT License.

[![As seen on Open Source Alternatives](https://www.opensourcealternatives.to/badge-osa.svg)](https://www.opensourcealternatives.to)
