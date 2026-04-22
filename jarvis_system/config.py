from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomllib


CONFIG_PATH = Path.home() / ".config" / "jarvis-system" / "config.toml"
DEFAULT_DB_PATH = Path.home() / ".local" / "share" / "jarvis-system" / "memory.sqlite3"


@dataclass
class ModeConfig:
    style: str = "brief"


@dataclass
class VoiceConfig:
    provider: str = "system"
    enabled: bool = True
    command: str = "say"
    voice: str = ""
    prefix: str = "Sir,"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "pNInz6obpgDQGcFmaJgB"
    elevenlabs_model_id: str = "eleven_flash_v2_5"
    stability: float = 0.5
    similarity_boost: float = 0.8
    style: float = 0.0
    use_speaker_boost: bool = True
    default_spoken_responses: bool = True


@dataclass
class MemoryConfig:
    db_path: str = str(DEFAULT_DB_PATH)


@dataclass
class ClaudeConfig:
    default_mode: str = "development"
    hook_name: str = "jarvis-voice"


@dataclass
class ModelConfig:
    provider: str = "claude-cli"
    claude_model: str = "sonnet"
    claude_effort: str = "medium"
    openai_model: str = "gpt-4.1-mini"
    openai_api_key: str = ""
    ollama_model: str = "qwen2.5:7b"
    ollama_base_url: str = "http://127.0.0.1:11434"


@dataclass
class AgentConfig:
    max_steps: int = 6
    planner_enabled: bool = True
    planning_threshold: int = 2
    max_actions_per_step: int = 3
    tool_retry_count: int = 2
    root_path: str = str(Path.home())
    log_path: str = str(Path.home() / ".local" / "share" / "jarvis-system" / "logs" / "agent-runs.jsonl")


@dataclass
class SearchConfig:
    provider: str = "duckduckgo"
    endpoint: str = ""
    api_key: str = ""


@dataclass
class BrowserConfig:
    provider: str = "playwright"
    headless: bool = True


@dataclass
class SpeechInputConfig:
    provider: str = "browser"
    wake_word: str = "Jarvis"
    continuous_listening: bool = False
    openai_model: str = "whisper-1"
    local_model: str = "tiny.en"
    local_compute_type: str = "int8"
    silence_ms: int = 2200
    max_recording_ms: int = 15000


@dataclass
class AppConfig:
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    search: SearchConfig = field(default_factory=SearchConfig)
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    speech_input: SpeechInputConfig = field(default_factory=SpeechInputConfig)
    modes: dict[str, ModeConfig] = field(
        default_factory=lambda: {
            "default": ModeConfig(style="terse"),
            "development": ModeConfig(style="brief"),
            "writing": ModeConfig(style="normal"),
            "research": ModeConfig(style="normal"),
            "conversation": ModeConfig(style="normal"),
        }
    )


def _expand_path(value: str) -> str:
    return str(Path(os.path.expanduser(value)).resolve())


def load_config(path: Path | None = None) -> AppConfig:
    config = AppConfig()
    target = path or CONFIG_PATH
    if not target.exists():
        return config

    with target.open("rb") as handle:
        raw = tomllib.load(handle)

    voice = raw.get("voice", {})
    if voice:
        config.voice = VoiceConfig(
            provider=str(voice.get("provider", config.voice.provider)),
            enabled=bool(voice.get("enabled", config.voice.enabled)),
            command=str(voice.get("command", config.voice.command)),
            voice=str(voice.get("voice", config.voice.voice)),
            prefix=str(voice.get("prefix", config.voice.prefix)),
            elevenlabs_api_key=str(voice.get("elevenlabs_api_key", os.environ.get("ELEVENLABS_API_KEY", config.voice.elevenlabs_api_key))),
            elevenlabs_voice_id=str(voice.get("elevenlabs_voice_id", config.voice.elevenlabs_voice_id)),
            elevenlabs_model_id=str(voice.get("elevenlabs_model_id", config.voice.elevenlabs_model_id)),
            stability=float(voice.get("stability", config.voice.stability)),
            similarity_boost=float(voice.get("similarity_boost", config.voice.similarity_boost)),
            style=float(voice.get("style", config.voice.style)),
            use_speaker_boost=bool(voice.get("use_speaker_boost", config.voice.use_speaker_boost)),
            default_spoken_responses=bool(voice.get("default_spoken_responses", config.voice.default_spoken_responses)),
        )
    else:
        config.voice.elevenlabs_api_key = os.environ.get("ELEVENLABS_API_KEY", "")

    memory = raw.get("memory", {})
    if memory:
        db_path = str(memory.get("db_path", config.memory.db_path))
        config.memory = MemoryConfig(db_path=_expand_path(db_path))

    claude = raw.get("claude", {})
    if claude:
        config.claude = ClaudeConfig(
            default_mode=str(claude.get("default_mode", config.claude.default_mode)),
            hook_name=str(claude.get("hook_name", config.claude.hook_name)),
        )

    model = raw.get("model", {})
    if model:
        config.model = ModelConfig(
            provider=str(model.get("provider", config.model.provider)),
            claude_model=str(model.get("claude_model", config.model.claude_model)),
            claude_effort=str(model.get("claude_effort", config.model.claude_effort)),
            openai_model=str(model.get("openai_model", config.model.openai_model)),
            openai_api_key=str(model.get("openai_api_key", os.environ.get("OPENAI_API_KEY", config.model.openai_api_key))),
            ollama_model=str(model.get("ollama_model", config.model.ollama_model)),
            ollama_base_url=str(model.get("ollama_base_url", config.model.ollama_base_url)),
        )
    else:
        config.model.openai_api_key = os.environ.get("OPENAI_API_KEY", "")

    agent = raw.get("agent", {})
    if agent:
        log_path = str(agent.get("log_path", config.agent.log_path))
        root_path = str(agent.get("root_path", config.agent.root_path))
        config.agent = AgentConfig(
            max_steps=int(agent.get("max_steps", config.agent.max_steps)),
            planner_enabled=bool(agent.get("planner_enabled", config.agent.planner_enabled)),
            planning_threshold=int(agent.get("planning_threshold", config.agent.planning_threshold)),
            max_actions_per_step=int(agent.get("max_actions_per_step", config.agent.max_actions_per_step)),
            tool_retry_count=int(agent.get("tool_retry_count", config.agent.tool_retry_count)),
            root_path=_expand_path(root_path),
            log_path=_expand_path(log_path),
        )

    search = raw.get("search", {})
    if search:
        config.search = SearchConfig(
            provider=str(search.get("provider", config.search.provider)),
            endpoint=str(search.get("endpoint", config.search.endpoint)),
            api_key=str(search.get("api_key", os.environ.get("JARVIS_SEARCH_API_KEY", config.search.api_key))),
        )
    else:
        config.search.api_key = os.environ.get("JARVIS_SEARCH_API_KEY", "")

    browser = raw.get("browser", {})
    if browser:
        config.browser = BrowserConfig(
            provider=str(browser.get("provider", config.browser.provider)),
            headless=bool(browser.get("headless", config.browser.headless)),
        )

    speech_input = raw.get("speech_input", {})
    if speech_input:
        config.speech_input = SpeechInputConfig(
            provider=str(speech_input.get("provider", config.speech_input.provider)),
            wake_word=str(speech_input.get("wake_word", config.speech_input.wake_word)),
            continuous_listening=bool(speech_input.get("continuous_listening", config.speech_input.continuous_listening)),
            openai_model=str(speech_input.get("openai_model", config.speech_input.openai_model)),
            local_model=str(speech_input.get("local_model", config.speech_input.local_model)),
            local_compute_type=str(speech_input.get("local_compute_type", config.speech_input.local_compute_type)),
            silence_ms=int(speech_input.get("silence_ms", config.speech_input.silence_ms)),
            max_recording_ms=int(speech_input.get("max_recording_ms", config.speech_input.max_recording_ms)),
        )

    modes = raw.get("modes", {})
    for name, values in modes.items():
        if isinstance(values, dict):
            config.modes[name] = ModeConfig(style=str(values.get("style", "brief")))

    return config


def ensure_parent_dir(path: str | Path) -> Path:
    resolved = Path(path).expanduser().resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved
