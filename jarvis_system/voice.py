from __future__ import annotations

import os
import subprocess

from .config import VoiceConfig


def speak(text: str, voice: VoiceConfig) -> None:
    if not text.strip():
        return
    if os.environ.get("CLARVIS_VOICE", "").lower() == "off":
        return
    if not voice.enabled or voice.provider != "system":
        return

    args = [voice.command]
    if voice.voice:
        args.extend(["-v", voice.voice])
    args.append(text)
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

