from __future__ import annotations

from dataclasses import dataclass


@dataclass
class WakeWordConfig:
    wake_word: str = "Jarvis"
    continuous: bool = False

