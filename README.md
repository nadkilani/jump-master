# Jump Master

**Talk to your PC.**

Ask Jump Master to sort a column in Excel, format a paragraph in Word or explain a chart as it changes. While you work, up to five browser Desks can research a question and bring the sources back in one table.

[**Download for Windows 11 x64**](https://github.com/nadkilani/jump-master/releases/download/v0.5.19/JumpMaster-Setup-x64.msi) · [Portable ZIP](https://github.com/nadkilani/jump-master/releases/download/v0.5.19/JumpMaster-Portable-x64.zip) · [SHA-256 checksums](https://github.com/nadkilani/jump-master/releases/download/v0.5.19/SHA256SUMS.txt) · [Release notes for 0.5.19](https://github.com/nadkilani/jump-master/releases/tag/v0.5.19) · [Website](https://nadkilani.github.io/jump-master/)

Free and open source. The installer and portable app are unsigned, so Windows may warn about an unknown publisher. Hosted models may charge for use.

![Jump Master in Live voice with Stop and Mute controls](docs/assets/app-live-light.png)

[Quickstart](#quickstart) · [What it does](#what-jump-master-does) · [Modes](#five-precision-modes) · [Compare with Skydive](#jump-master-vs-openai-skydive) · [Privacy and safety](#privacy-and-safety) · [User guide](pc/README.md) · [MIT license](LICENSE)

---

## What Jump Master does

### Live voice

Choose an app, click **Start Live** and say what you want to do. Jump Master shows what it heard and the steps it took. Use **Mute** to pause the microphone or **Stop** to end the session.

With Gemini Live, turn on **Follow visual changes** to ask about a chart or a small status light while it updates. Jump Master asks before sharing changes between turns. [Set up Live voice](pc/README.md#live-voice).

![The Jump Master pill during a Live session, with the audio meter, the heard words, Mute and Stop](pc/screenshots/companion.png)

### Parallel research with Desks

Open **Desks** to check several websites at once in separate signed-out browsers. Try “Find each company’s cheapest paid plan and link to the price.”

- Choose **Show only results to review** to find failed searches and answers that don’t match their sources. A rise of 12% and a drop of 12% now count as different values.
- Export the full table to Excel or PowerPoint, even if Office isn’t installed. [Read the Desks guide](pc/DESKS.md).

### Things to try
- *"Open Notepad and write a shopping list for pancakes."*
- *"Make the title bold and center it."*
- *"Where do I change the page margins?"* — highlights the exact control with an amber ring and label without clicking.
- *"Click OK when the dialog shows up."* — waits for the target to appear and acts automatically.
- Press **Ctrl + Space** anywhere to summon the floating companion bar and type instead of talking.

---

## Five precision modes

| Mode | What it does |
|---|---|
| **Drive** | Uses the real pointer and keyboard on the whole desktop or inside one app. Default on first install. |
| **Background** | Clicks and types inside one chosen app while your mouse stays yours. |
| **Guide** | Draws crisp amber rings, arrows, boxes, and numbered steps. Touches nothing. |
| **Dry run** | Plans every step in plain text before anything executes. Touches nothing. |
| **Desks** | Runs up to 5 isolated headless browsers in parallel and collects structured answers into one table. |

---

## Choose a model

| Use case | Provider | Network & cost |
|---|---|---|
| **Live voice + screen** | Gemini Live or OpenAI Realtime | Free daily Gemini tier or pay-as-you-go API key |
| **Typed desktop tasks & Desks** | OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, Vercel AI Gateway, ChatGPT plan (Codex CLI), or any OpenAI-compatible server | Your API key or existing plan |
| **Local vision** | Ollama or LM Studio (`localhost`) | Runs on your PC |
| **Local commands** | Windows UI Automation | No key needed. [Try Excel and Word](docs/windows/office-demo.md) |
| **Practice** | Offline demo | Simulated screen, no key or network |

---

## Quickstart

1. Compare the download with its [SHA-256 checksum](https://github.com/nadkilani/jump-master/releases/download/v0.5.19/SHA256SUMS.txt). Run the installer or extract the ZIP and open `JumpMaster.exe`.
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
