# Jump Master

**Talk to your Windows PC. Watch it work.**

Jump Master is a free, MIT open-source desktop assistant for **Windows 11 x64**. Speak naturally to control any desktop app in under a second, steer from a small floating pill, or spin up parallel browser **Desks** that research the web and export straight to Excel and PowerPoint—while your screen stays yours.

[**Download for Windows (MSI)**](https://github.com/nadkilani/jump-master/releases/download/v0.5.16/JumpMaster-Setup-x64.msi) · [**Portable ZIP**](https://github.com/nadkilani/jump-master/releases/download/v0.5.16/JumpMaster-Portable-x64.zip) · [**Website**](https://nadkilani.github.io/jump-master/) · [Release v0.5.16](https://github.com/nadkilani/jump-master/releases/tag/v0.5.16) · [SHA-256 Checksums](https://github.com/nadkilani/jump-master/releases/download/v0.5.16/SHA256SUMS.txt)

![Jump Master Flight Deck UI during a Live voice session showing user speech, reply, executed steps, Stop and Mute controls](pc/screenshots/home-live.png)

| **0.7 s** | **19–31 ms** | **296 / 300** | **$0** |
|---|---|---|---|
| Voice to first action on Gemini Live (1.0 s on OpenAI Realtime) | Native click dispatch in Chrome, Edge, Firefox & Explorer | Spoken requests nailed on real Gemini Live ([benchmarks](docs/benchmarks.md)) | App cost — bring your own key, local model, or zero-cloud commands |

[Quickstart](#quickstart-in-60-seconds) · [What it does](#what-jump-master-does) · [Modes & Models](#five-precision-modes) · [vs OpenAI Skydive](#jump-master-vs-openai-skydive) · [Privacy & Safety](#privacy-and-safety) · [Full Guide](pc/README.md) · [MIT License](LICENSE)

---

## What Jump Master does

### 1. Sub-second Live voice & floating pill
Click **Start Live** and talk. Jump Master sends a compact numbered list of native Windows UI Automation controls alongside the screen, so the model picks the exact button and Jump Master clicks it in **19–31 ms**.
- **A small floating pill**: while Jump Master works it shows a 48 px pill with a live audio meter, the app it is working in and the words it heard. The pill has **Mute**, **Stop** and, once a step can be taken back, a one-click **Undo**. It never takes focus from the app you are in, and it moves aside when the next click is underneath it.
- **Natural interruption**: talk over Jump Master with headphones, move your mouse to interrupt a step, or press **Esc twice** to stop everything immediately.

![The Jump Master pill during a Live session, with the audio meter, the heard words, Mute and Stop](pc/screenshots/companion.png)

### 2. Parallel Desks — multi-browser research without losing your mouse
Open **Desks** to run up to **5 isolated headless browsers simultaneously** while you keep working in your own windows.
- Ask one question across a list of sites or companies (e.g., *"Find the cheapest paid plan, free tier, and source URL"*).
- Watch live tiles stream structured answers into **one clean table**.
- Export directly to native **`.xlsx` spreadsheets** or **`.pptx` presentations** with zero Office installation required, or click **Take over** / **Hand back** on any browser at any time.
- Read the full [Desks guide](pc/DESKS.md).

### 3. Real desktop automation across the apps you already use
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

## Bring your own model — or none at all

| Use case | Provider | Network & cost |
|---|---|---|
| **Live voice + screen** | Gemini Live or OpenAI Realtime | Free daily Gemini tier or pay-as-you-go API key |
| **Typed desktop tasks & Desks** | OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, Vercel AI Gateway, ChatGPT plan (Codex CLI), or any OpenAI-compatible server | Your API key or existing plan |
| **100% local vision** | Ollama or LM Studio (`localhost`) | Nothing leaves your PC ($0) |
| **Zero-cloud instant controls** | Local commands (Windows UI Automation) | No model, no key, no network ($0) — including [voice Excel & Word commands](docs/windows/office-demo.md) |
| **Instant sandbox** | Offline demo | Simulated screen, no key or network |

---

## Quickstart in 60 seconds

**Requirements:** Windows 11 (64-bit) and a microphone (optional if typing).

1. **Install or unzip** — Download [`JumpMaster-Setup-x64.msi`](https://github.com/nadkilani/jump-master/releases/download/v0.5.16/JumpMaster-Setup-x64.msi) and run it, or extract [`JumpMaster-Portable-x64.zip`](https://github.com/nadkilani/jump-master/releases/download/v0.5.16/JumpMaster-Portable-x64.zip) and launch `JumpMaster.exe`.
   - *SmartScreen note:* Open-source releases are currently unsigned ([#35](https://github.com/nadkilani/jump-master/issues/35)). Click **More info → Run anyway** after verifying the checksum below. (PCs with Windows Smart App Control enabled block unsigned binaries.)
2. **Add a free Gemini key (or go local)** — Click **Get a free key** to open Google AI Studio, copy your key, and switch back. Jump Master reads it, validates it, and saves it encrypted with Windows DPAPI. Prefer zero setup? Click **Use another service** for OpenAI, Ollama, or Local commands, or choose **Run the demo** from the tray icon's menu.
3. **Click Start Live and talk** — Say *"Open Notepad and type hello."* Press **Esc twice** at any time to stop everything.

<details>
<summary>Verify SHA-256 checksum before running</summary>

Download `SHA256SUMS.txt` from the [v0.5.16 release](https://github.com/nadkilani/jump-master/releases/tag/v0.5.16) into the same folder and run in PowerShell:

```powershell
Get-FileHash -Algorithm SHA256 .\JumpMaster-Setup-x64.msi
Get-FileHash -Algorithm SHA256 .\JumpMaster-Portable-x64.zip
```

</details>

---

## Speed & reliability

Measured on recorded speech played against the live services. See [docs/benchmarks.md](docs/benchmarks.md) for full methodology, hardware, and tables.

| Benchmark | Result |
|---|---|
| Voice end to first action (Gemini Live) | **0.7 s** |
| Voice end to first action (OpenAI Realtime) | **1.0 s** |
| Spoken task accuracy — Gemini Live (30 tasks × 10) | **296 / 300** (measured on v0.5.15) |
| Spoken task accuracy — OpenAI Realtime (30 tasks × 2) | **58 / 60** (v0.5.12) |
| Native click dispatch (Chrome, Edge, Firefox, Explorer, Paint) | **19 – 31 ms** |
| Click Start Live to listening | **0.4 s** |
| A new button on screen to its click — Gemini Live (after v0.5.15, not released yet) | **0.4 s**, 20 / 20 tries |
| Five longer jobs — Gemini Live (5 jobs × 10, after v0.5.15, not released yet) | **46 / 50** |

---

## Jump Master vs OpenAI Skydive

OpenAI [Skydive](https://openai.com/index/meet-skydive/) runs on Mac and Windows inside the ChatGPT app, on a ChatGPT Pro plan or a Business Premium seat. Jump Master is a free, open-source app for Windows 11 that runs on your own key, with a choice of models and parallel browser Desks.

| | OpenAI Skydive | Jump Master v0.5.16 |
|---|---|---|
| **Platform** | macOS 26+ and Windows, in the ChatGPT app | **Windows 11 x64** |
| **Price** | ChatGPT Pro or Business Premium (Plus has a trial of 60 minutes a week until 2 January 2027) | **$0 app** (free Gemini tier, BYO key, or free local models) |
| **Availability** | Excludes EEA, UK, Switzerland | **Worldwide** |
| **Usage limits** | Weekly hour caps (~5 h Pro 100 / ~25 h Pro 500) | **No app caps**, no session time limit |
| **Models** | OpenAI GPT-6 only | **Gemini Live, OpenAI Realtime, Anthropic, DeepSeek, Ollama, LM Studio, or zero-cloud** |
| **Parallel research** | Single desktop session | **Parallel Desks** (up to 5 isolated browsers → `.xlsx` / `.pptx`) |
| **Safety & stop** | Approval gates, Esc twice | **Approval gates, Esc twice, one-click Undo, DPAPI encryption** |
| **Source code** | Closed source | **MIT open source** |

*Skydive details reflect OpenAI's [announcement](https://openai.com/index/meet-skydive/) and [help article](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac) as of December 2026. Independent project; no affiliation with OpenAI.*

---

## Privacy and safety

- **Zero accounts, zero telemetry.** Jump Master never phones home.
- **Encrypted at rest.** API keys and settings are encrypted for your Windows user via DPAPI.
- **Explicit approval gates.** Always pauses for **Allow once / Decline / Stop** before sending a message, deleting files, paying, or entering a password.
- **Automatic password masking.** Password fields are blacked out in screenshots and stripped from control lists wherever apps mark them. You can also blocklist apps that must never be shared.
- **Optional local Test log.** Off by default; turn on **Keep a test log** in Settings to save redacted JSONL logs to `Documents\Jump Master\Test log` and pack them into a zip for bug reports.
- **Provider transparency.** Hosted models receive your request, shared screen/controls, and (in Live) microphone audio under your provider's terms (note: Google's unpaid Gemini API tier may use data to improve its products; billing enabled does not). Local commands and Ollama/LM Studio keep 100% of data on your PC.

---

## Architecture & documentation

Jump Master pairs a native **C# / WPF** Flight Deck interface ([`pc/`](pc)) with a **Python** agent worker ([`src/freefall/`](src/freefall)) and a **Rust** Windows UI Automation & DevTools client ([`clients/windows/`](clients/windows)) communicating over authenticated loopback.

- [**Full User Guide**](pc/README.md) — every mode, shortcut, routine, MCP integration, and Workspace preview
- [**Desks Guide**](pc/DESKS.md) — parallel browser automation and `.xlsx` / `.pptx` export
- [**Benchmarks**](docs/benchmarks.md) — latency and accuracy methodology
- [**Architecture**](pc/ARCHITECTURE.md) · [**Flight Deck Design System**](pc/DESIGN.md) · [**Build from Source**](pc/README.md#developer-rebuild)
- [**Report a Bug**](https://github.com/nadkilani/jump-master/issues/new) — attach a packed Test log (omit keys and private screenshots)

Built on [Freefall](https://github.com/walidboulanouar/freefall/tree/4ddb9ab5ba59b7576f63ae4d8a7423344bd25bee) ([upstream docs](README.upstream.md)). MIT License.

[![As seen on Open Source Alternatives](https://www.opensourcealternatives.to/badge-osa.svg)](https://www.opensourcealternatives.to)
