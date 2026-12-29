# Solus

**Solus** is a Grok-powered desktop computer-use agent from **Alphonso Henry / Henlistic Group LLC**. Type a task, review the plan, approve risky steps, and watch a live log. Dry-run is on by default: Solus shows what it would do and does not click or type until you turn dry-run off.

This repository is the Phase 1 Windows MVP.

## What Solus does

- Small Tauri 2 chat/task window and a tray icon
- Windows control layer in Rust: screenshots, UI Automation tree, mouse/keyboard via SendInput, window list and focus
- Python brain: instant commands, planner model, fast decision model, change-gated screenshots
- Grok models through the xAI API (`https://api.x.ai/v1`)
- Safety gate, redaction, password-field blackout, Esc-twice kill switch, per-session action cap
- Local MCP server on `127.0.0.1` with a random bearer token

Voice and speech-to-text are a Phase 2 interface only (`brain/solus_brain/voice.py`).

## Architecture

```mermaid
flowchart LR
  UI[Tauri 2 shell<br/>chat, plan, log, settings, tray]
  Brain[Python brain<br/>instant commands, planner, safety]
  Control[Rust control layer<br/>UIA, screenshot, SendInput]
  XAI[xAI API<br/>grok-4.5 planner<br/>fast non-reasoning model]
  MCP[Local MCP<br/>127.0.0.1 + bearer token]
  OS[Windows desktop]

  UI -->|JSON lines| Brain
  Brain -->|HTTPS| XAI
  Brain -->|loopback JSON| Control
  Control --> OS
  MCP --> Brain
  UI -->|keychain| Key[(Windows Credential Manager)]
```

1. The Tauri shell stores the xAI key in the OS keychain and starts the brain.
2. Instant commands (`open Notepad`, `press ctrl+c`, `scroll down`) skip the LLM.
3. Other tasks go to the planner model. The fast model can refine or stop a step.
4. Every action passes the safety gate. Dry-run logs the action and skips execution.
5. Risky live actions ask for confirmation. No answer means deny.
6. Password fields are marked secure, blacked out in screenshots, and never typed from a log.

## Prerequisites (Windows)

- Windows 10/11 x64
- [Node.js 22+](https://nodejs.org/)
- [Rust stable](https://rustup.rs/) with the MSVC toolchain
- [Python 3.11+](https://www.python.org/)
- WebView2 (already on current Windows)
- Visual Studio Build Tools with the C++ workload (for Tauri)

## Setup

```powershell
git clone https://github.com/andreh2jm/Henlistic.git
cd Henlistic
python -m pip install -e "./brain[dev]"
npm install
```

Copy `.env.example` only if you run the brain from a terminal. The desktop app does **not** read a committed `.env`. Put the key in Settings; Solus writes it to Windows Credential Manager.

Optional terminal fallback:

```powershell
$env:XAI_API_KEY = "your-key"
```

## Run from source

```powershell
# Terminal 1 is not required: the Tauri app starts the brain.
npm run tauri dev
```

Brain-only dry run (fake desktop on non-Windows, real control on Windows when `solus-control` is running):

```powershell
python -m solus_brain --task "open Notepad"
python -m solus_brain --status
```

## Build a Windows installer

```powershell
cargo build -p solus-control --release
copy target\release\solus-control.exe src-tauri\solus-control-x86_64-pc-windows-msvc.exe
npm run tauri build
```

Installers land in:

- `src-tauri/target/release/bundle/nsis/`
- `src-tauri/target/release/bundle/msi/`

CI on `windows-latest` builds the same artifacts and uploads them from the workflow run.

## Tests

```powershell
python -m pytest -q brain/tests
ruff check brain/solus_brain brain/tests
cargo test -p solus-control
```

Covered: safety gate, redaction, instant-command parser, planner loop with a mocked model, kill switch, change gate, MCP auth.

## Safety model

| Rule | Behavior |
| --- | --- |
| Dry-run | **On by default.** Each action is shown and logged; nothing is clicked or typed. |
| Confirmation | Required for typing into fields, purchases/payments, sending messages/email, deleting, system settings, and terminal commands. |
| No answer | Deny. Timeout or a missing confirm channel is a deny. |
| Password fields | Detected through UI Automation, blacked out in screenshots, never typed from a plan or a log. |
| Logs | Typed text and secrets are redacted. Logs keep length and kind only. |
| Kill switch | **Esc pressed twice** within one second stops the session. Tray **Stop** does the same. |
| Action cap | Default 25 actions per session. |
| API key | OS keychain / Credential Manager. Never stored in `settings.json`. |

## Models

| Role | Default | Setting |
| --- | --- | --- |
| Planner | `grok-4.5` | Settings → Planner model |
| Fast decision | `grok-4.20-0309-non-reasoning` | Settings → Fast model |

Base URL: `https://api.x.ai/v1`. Both ids are configurable.

Without a key, the brain uses a small demo planner so the UI can still dry-run `open Notepad`.

## Local MCP

See [docs/mcp.md](docs/mcp.md). Tools: `solus_status`, `solus_screenshot`, `solus_stop`, `solus_run_task`. Bound to localhost only.

## Roadmap

| Phase | Scope |
| --- | --- |
| **1. Windows MVP** | Typed tasks, dry-run, safety gate, Tauri shell, Windows control, local MCP stub. **This release.** |
| **2. Voice + fast model** | Push-to-talk, STT, tighter fast-model loop. |
| **3. Background / private mode** | Act without moving the pointer; capture one app. |
| **4. MCP + installer polish** | Full Grok Bot hookup, signed installer, bundled Python runtime. |
| **5. macOS / Linux** | Native control layers for the other desktops. |

## License

Apache-2.0. Copyright 2026 Alphonso Henry / Henlistic Group LLC.

Solus is a rebuild informed by [openSkydive](https://github.com/ThinkFlowLab/openSkydive) (Apache-2.0) and [Freefall](https://github.com/walidboulanouar/freefall) (MIT). See [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
