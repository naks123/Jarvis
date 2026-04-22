# Jarvis

Jarvis is a local desktop voice assistant with a floating Electron HUD, tool-driven agent runtime, persistent memory, and desktop control primitives.

It is designed to feel like an on-screen assistant presence, not a chatbot or dashboard:

- click the hologram to talk
- Jarvis listens, reasons, and responds out loud
- the HUD shows live states for listening, thinking, acting, and speaking
- tools stay behind the scenes unless they are actively being used

## Current State

The project is working as an early desktop assistant prototype with a strong local-first foundation:

- Electron desktop shell with always-on-top overlay UI
- Python agent backend with ReAct-style execution
- dynamic tools for files, apps, terminal, browser, clipboard, screenshots, reminders, weather, and system status
- SQLite memory graph for facts, events, and recall
- system voice output today, with ElevenLabs support when configured
- local speech-to-text path via `faster-whisper`

The assistant is still under active development. The biggest remaining work is production-grade speech orchestration and a more polished, zero-friction setup flow.

## Architecture

### Desktop shell

- `desktop/main.js`
- `desktop/preload.js`

Electron owns the app window, tray behavior, shortcut bridge, and backend lifecycle.

### Voice HUD

- `dashboard/server.py`
- `dashboard/assistant_state.py`
- `dashboard/static/`

This is the floating assistant presence: orb animation, transcript preview, state labels, and spoken-response loop.

### Agent runtime

- `agent/`
- `orchestrator/`

This layer handles planning, tool selection, execution, logging, and final response generation.

### Tools

- `tools/`

The tool registry currently includes:

- file search and file operations
- browser automation
- terminal execution
- app launch/control
- clipboard access
- screenshot capture
- weather lookup
- reminders
- system status

### Memory

- `jarvis_system/memory.py`
- `memory/`

The memory layer stores events, facts, and retrieval context in SQLite.

### Speech

- `voice/tts.py`
- `voice/stt.py`
- `voice/wakeword.py`

Speech output supports system TTS and ElevenLabs. Speech input supports a browser fallback plus a local `faster-whisper` path.

## Quick Start

### 1. Clone the repo

```bash
git clone https://github.com/naks123/Jarvis.git
cd Jarvis
```

### 2. Install desktop dependencies

```bash
npm install
```

### 3. Copy the config

```bash
mkdir -p ~/.config/jarvis-system
cp config/config.example.toml ~/.config/jarvis-system/config.toml
```

### 4. Optional: install local speech-to-text

This gives Jarvis a local listening path without requiring an OpenAI key.

```bash
python3 -m venv .venv-stt
./.venv-stt/bin/pip install --upgrade pip
./.venv-stt/bin/pip install faster-whisper
```

Then update `~/.config/jarvis-system/config.toml`:

```toml
[speech_input]
provider = "faster-whisper"
local_model = "tiny.en"
local_compute_type = "int8"
silence_ms = 2200
max_recording_ms = 15000
```

### 5. Optional: use ElevenLabs for spoken responses

```toml
[voice]
provider = "elevenlabs"
enabled = true
elevenlabs_api_key = "YOUR_ELEVENLABS_KEY"
elevenlabs_voice_id = "pNInz6obpgDQGcFmaJgB"
elevenlabs_model_id = "eleven_flash_v2_5"
stability = 0.5
similarity_boost = 0.8
style = 0.0
use_speaker_boost = true
```

If you do not configure ElevenLabs, Jarvis falls back to the macOS system voice.

### 6. Launch the desktop app

```bash
npm run desktop:start
```

You can also use:

```bash
./run_desktop_app.sh
```

## How To Use It

- Click the orb once to start talking.
- Click again to stop capture early.
- Jarvis will transcribe your request, run tools if needed, and respond out loud.
- The HUD stays small and always-on-top so it feels like a desktop presence instead of a workspace.

Examples:

- "Open Spotify"
- "Find my resume"
- "Take a screenshot"
- "What is the weather today?"
- "Search the web for Purdue deadlines and summarize it"

## Configuration Notes

The main runtime config lives at:

- `~/.config/jarvis-system/config.toml`

Important sections:

- `[voice]`
- `[model]`
- `[speech_input]`
- `[agent]`

The example config is in:

- `config/config.example.toml`

## Validation

Useful local checks:

```bash
node --check dashboard/static/app.js
node --check desktop/main.js
python3 -m py_compile dashboard/server.py voice/stt.py jarvis_system/config.py
python3 -m py_compile dashboard/assistant_state.py
```

## Roadmap

Near-term priorities:

- more reliable end-to-end voice orchestration
- better first-run setup flow for local STT and premium TTS
- wake phrase support without fragile browser dependencies
- stronger desktop control polish
- richer memory-driven personalization

## Repo Layout

```text
agent/           Agent runtime and model adapters
config/          Example configuration
dashboard/       Local HUD server and frontend
desktop/         Electron shell
jarvis_system/   Core config and memory primitives
memory/          Retrieval helpers
orchestrator/    Planning, supervision, and logging
scripts/         Local helper scripts
tests/           Tests
tools/           Tool registry and integrations
voice/           TTS, STT, and wakeword modules
```

## License

No license has been added yet.
