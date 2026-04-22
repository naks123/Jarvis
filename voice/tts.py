from __future__ import annotations

import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from jarvis_system.config import VoiceConfig
from jarvis_system.voice import speak


ELEVENLABS_TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"


@dataclass
class SynthesizedSpeech:
    audio_bytes: bytes
    mime_type: str
    provider: str


def synthesize_speech(text: str, config: VoiceConfig) -> SynthesizedSpeech:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Text is required for synthesis")

    if config.provider == "elevenlabs" and config.elevenlabs_api_key:
        return _synthesize_with_elevenlabs(cleaned, config)
    return _synthesize_with_system_voice(cleaned, config)


def _synthesize_with_elevenlabs(text: str, config: VoiceConfig) -> SynthesizedSpeech:
    import json

    request = urllib.request.Request(
        ELEVENLABS_TTS_URL.format(voice_id=config.elevenlabs_voice_id),
        data=json.dumps(
            {
                "text": text,
                "model_id": config.elevenlabs_model_id,
                "voice_settings": {
                    "stability": config.stability,
                    "similarity_boost": config.similarity_boost,
                    "style": config.style,
                    "use_speaker_boost": config.use_speaker_boost,
                },
            }
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
            "xi-api-key": config.elevenlabs_api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return SynthesizedSpeech(response.read(), "audio/mpeg", "elevenlabs")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"ElevenLabs synthesis failed: {detail}") from exc


def _synthesize_with_system_voice(text: str, config: VoiceConfig) -> SynthesizedSpeech:
    with tempfile.TemporaryDirectory(prefix="jarvis-tts-") as tmp_dir:
        aiff_path = Path(tmp_dir) / "speech.aiff"
        wav_path = Path(tmp_dir) / "speech.wav"

        args = [config.command]
        if config.voice:
            args.extend(["-v", config.voice])
        args.extend(["-o", str(aiff_path), text])
        subprocess.run(args, check=True, capture_output=True)

        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@22050", str(aiff_path), str(wav_path)],
            check=True,
            capture_output=True,
        )
        return SynthesizedSpeech(wav_path.read_bytes(), "audio/wav", "system")


class VoiceAgent:
    def __init__(self, config: VoiceConfig) -> None:
        self.config = config

    def speak(self, text: str) -> None:
        speak(text, self.config)

    def synthesize(self, text: str) -> SynthesizedSpeech:
        return synthesize_speech(text, self.config)
