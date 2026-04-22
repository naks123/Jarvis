from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from typing import Any


def iso_now() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def compact_for_voice(text: str, max_parts: int = 3, max_chars: int = 260) -> str:
    cleaned = re.sub(r"`([^`]+)`", r"\1", text)
    cleaned = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\|.*\|", "", cleaned)
    cleaned = re.sub(r"[*_>-]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""

    parts = re.split(r"(?<=[.!?])\s+|\s{2,}", cleaned)
    selected: list[str] = []
    total = 0
    for part in parts:
        segment = part.strip(" -")
        if not segment:
            continue
        if total + len(segment) > max_chars and selected:
            break
        selected.append(segment)
        total += len(segment)
        if len(selected) >= max_parts:
            break
    return " ".join(selected)[:max_chars].strip()


def compact_for_display(text: str, max_chars: int = 420) -> str:
    cleaned = compact_for_voice(text, max_parts=5, max_chars=max_chars)
    return cleaned or text[:max_chars]


@dataclass
class ActionItem:
    label: str
    detail: str
    created_at: str = field(default_factory=iso_now)


class AssistantHudState:
    def __init__(self) -> None:
        self._lock = Lock()
        self.mode = "idle"
        self.last_heard = ""
        self.partial_transcript = ""
        self.last_reply = ""
        self.last_spoken_reply = ""
        self.updated_at = iso_now()
        self.actions: list[ActionItem] = []

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "mode": self.mode,
                "lastHeard": self.last_heard,
                "partialTranscript": self.partial_transcript,
                "lastReply": self.last_reply,
                "lastSpokenReply": self.last_spoken_reply,
                "updatedAt": self.updated_at,
                "actions": [item.__dict__ for item in self.actions[:16]],
            }

    def set_mode(self, mode: str, partial_transcript: str = "") -> None:
        with self._lock:
            self.mode = mode
            self.partial_transcript = partial_transcript
            self.updated_at = iso_now()

    def heard(self, transcript: str) -> None:
        with self._lock:
            self.last_heard = transcript
            self.partial_transcript = ""
            self.mode = "thinking"
            self.updated_at = iso_now()

    def reply(self, text: str, spoken_text: str, actions: list[dict[str, Any]] | None = None) -> None:
        with self._lock:
            self.last_reply = text
            self.last_spoken_reply = spoken_text
            self.mode = "idle"
            self.updated_at = iso_now()
            if actions:
                for action in reversed(actions):
                    self.actions.insert(0, ActionItem(label=action["label"], detail=action["detail"]))
                self.actions = self.actions[:16]

    def error(self, message: str) -> None:
        with self._lock:
            self.mode = "idle"
            self.last_reply = message
            self.actions.insert(0, ActionItem(label="error", detail=message))
            self.actions = self.actions[:16]
            self.updated_at = iso_now()

    def speaking(self) -> None:
        with self._lock:
            self.mode = "speaking"
            self.updated_at = iso_now()

    def stopped_speaking(self) -> None:
        with self._lock:
            if self.mode == "speaking":
                self.mode = "idle"
            self.updated_at = iso_now()


def extract_action_feed(result: Any) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    for step in getattr(result, "steps", []):
        for action in step.actions:
            payload = action["input"]
            tool = action["tool"]
            actions.append(
                {
                    "label": _humanize_tool_name(tool),
                    "detail": _humanize_action_detail(tool, payload),
                }
            )
    return actions[:12]


def _humanize_tool_name(tool: str) -> str:
    names = {
        "filesystem": "Files",
        "terminal": "Terminal",
        "app_control": "Apps",
        "browser_automation": "Browser",
        "web_search": "Research",
        "screen_capture": "Screen",
        "weather_lookup": "Weather",
        "clipboard": "Clipboard",
        "system_status": "System",
        "reminders": "Reminders",
    }
    return names.get(tool, tool.replace("_", " ").title())


def _humanize_action_detail(tool: str, payload: dict[str, Any]) -> str:
    if tool == "filesystem":
        action = payload.get("action", "inspect")
        target = payload.get("path") or payload.get("query") or "your files"
        return f"{action.replace('_', ' ')}: {target}"
    if tool == "app_control":
        action = payload.get("action", "open app").replace("_", " ")
        target = payload.get("target", "requested app")
        return f"{action}: {target}"
    if tool == "browser_automation":
        action = payload.get("action", "browse").replace("_", " ")
        target = payload.get("url", "requested page")
        return f"{action}: {target}"
    if tool == "web_search":
        return f"Searching for {payload.get('query', 'your topic')}"
    if tool == "weather_lookup":
        return f"Checking weather for {payload.get('location', 'your area')}"
    if tool == "screen_capture":
        return "Capturing the current screen"
    if tool == "clipboard":
        return f"{payload.get('action', 'using clipboard').replace('_', ' ')}"
    if tool == "system_status":
        return f"Checking {payload.get('action', 'system status')}"
    if tool == "reminders":
        return f"{payload.get('action', 'update').replace('_', ' ')} reminder"
    if tool == "terminal":
        command = str(payload.get("command", "")).strip()
        return command[:120] if command else "Running a terminal command"
    return json.dumps(payload)[:180]
