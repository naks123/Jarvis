from __future__ import annotations

import importlib
import json
import sys
import tempfile
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from jarvis_system.config import AppConfig


OPENAI_TRANSCRIPTIONS_URL = "https://api.openai.com/v1/audio/transcriptions"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
VENV_SITE_PACKAGES = (
    PROJECT_ROOT
    / ".venv-stt"
    / "lib"
    / f"python{sys.version_info.major}.{sys.version_info.minor}"
    / "site-packages"
)
_MODEL_CACHE: dict[tuple[str, str], object] = {}


@dataclass
class SpeechToTextProvider:
    provider: str = "disabled"

    def transcribe_audio(self, _: bytes, filename: str = "speech.webm", mime_type: str = "audio/webm") -> str:
        raise RuntimeError("Speech-to-text is not configured in this environment yet")


class BrowserFallbackSpeechToTextProvider(SpeechToTextProvider):
    def __init__(self) -> None:
        super().__init__(provider="browser")

    def transcribe_audio(self, _: bytes, filename: str = "speech.webm", mime_type: str = "audio/webm") -> str:
        raise RuntimeError("Browser speech recognition is active, so server transcription is disabled")


class OpenAISpeechToTextProvider(SpeechToTextProvider):
    def __init__(self, api_key: str, model: str) -> None:
        super().__init__(provider="openai")
        self.api_key = api_key
        self.model = model

    def transcribe_audio(self, audio_bytes: bytes, filename: str = "speech.webm", mime_type: str = "audio/webm") -> str:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        if not audio_bytes:
            raise RuntimeError("No audio was captured")

        content_type, body = _encode_multipart_form_data(
            fields={"model": self.model, "temperature": "0"},
            files={"file": (filename, mime_type, audio_bytes)},
        )

        request = urllib.request.Request(
            OPENAI_TRANSCRIPTIONS_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": content_type,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"OpenAI transcription failed: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI transcription failed: {exc}") from exc

        transcript = str(payload.get("text", "")).strip()
        if not transcript:
            raise RuntimeError("OpenAI transcription returned an empty transcript")
        return transcript


class FasterWhisperSpeechToTextProvider(SpeechToTextProvider):
    def __init__(self, model_name: str, compute_type: str) -> None:
        super().__init__(provider="faster-whisper")
        self.model_name = model_name
        self.compute_type = compute_type

    def transcribe_audio(self, audio_bytes: bytes, filename: str = "speech.webm", mime_type: str = "audio/webm") -> str:
        if not audio_bytes:
            raise RuntimeError("No audio was captured")

        WhisperModel = _load_whisper_model_class()
        model = _get_or_create_model(WhisperModel, self.model_name, self.compute_type)

        suffix = Path(filename).suffix or _suffix_for_mime_type(mime_type)
        with tempfile.NamedTemporaryFile(prefix="jarvis-stt-", suffix=suffix, delete=False) as handle:
            handle.write(audio_bytes)
            temp_path = Path(handle.name)

        try:
            segments, _ = model.transcribe(
                str(temp_path),
                beam_size=1,
                language="en",
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 250},
            )
            transcript = " ".join(segment.text.strip() for segment in segments if getattr(segment, "text", "").strip()).strip()
        finally:
            temp_path.unlink(missing_ok=True)

        if not transcript:
            raise RuntimeError("Local transcription returned an empty transcript")
        return transcript


def build_speech_to_text_provider(config: AppConfig) -> SpeechToTextProvider:
    provider = config.speech_input.provider.lower().strip()
    if provider == "openai":
        return OpenAISpeechToTextProvider(config.model.openai_api_key, config.speech_input.openai_model)
    if provider in {"local", "faster-whisper", "faster_whisper"}:
        return FasterWhisperSpeechToTextProvider(
            config.speech_input.local_model,
            config.speech_input.local_compute_type,
        )
    return BrowserFallbackSpeechToTextProvider()


def _load_whisper_model_class():
    if VENV_SITE_PACKAGES.exists():
        site_path = str(VENV_SITE_PACKAGES)
        if site_path not in sys.path:
            sys.path.insert(0, site_path)
    try:
        module = importlib.import_module("faster_whisper")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Local faster-whisper is not installed. Install it in /Users/rajeshiyer_1/projects/jarvis-system/.venv-stt first."
        ) from exc
    return getattr(module, "WhisperModel")


def _get_or_create_model(WhisperModel, model_name: str, compute_type: str):
    key = (model_name, compute_type)
    if key not in _MODEL_CACHE:
        _MODEL_CACHE[key] = WhisperModel(model_name, device="auto", compute_type=compute_type)
    return _MODEL_CACHE[key]


def _suffix_for_mime_type(mime_type: str) -> str:
    if "mp4" in mime_type:
        return ".m4a"
    if "ogg" in mime_type:
        return ".ogg"
    if "wav" in mime_type:
        return ".wav"
    return ".webm"


def _encode_multipart_form_data(
    *,
    fields: dict[str, str],
    files: dict[str, tuple[str, str, bytes]],
) -> tuple[str, bytes]:
    boundary = f"----JarvisBoundary{uuid.uuid4().hex}"
    lines = bytearray()

    for name, value in fields.items():
        lines.extend(f"--{boundary}\r\n".encode("utf-8"))
        lines.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        lines.extend(str(value).encode("utf-8"))
        lines.extend(b"\r\n")

    for field_name, (filename, mime_type, payload) in files.items():
        lines.extend(f"--{boundary}\r\n".encode("utf-8"))
        lines.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode("utf-8")
        )
        lines.extend(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
        lines.extend(payload)
        lines.extend(b"\r\n")

    lines.extend(f"--{boundary}--\r\n".encode("utf-8"))
    return f"multipart/form-data; boundary={boundary}", bytes(lines)
