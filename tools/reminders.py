from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .base import Tool, ToolSpec


class RemindersTool(Tool):
    spec = ToolSpec(
        name="reminders",
        description="Create or list lightweight local reminders stored on this machine.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "list"]},
                "title": {"type": "string"},
                "due": {"type": "string"},
            },
            "required": ["action"],
        },
        output_schema={"type": "object"},
    )

    def __init__(self, root: str | Path) -> None:
        self.path = Path(root).expanduser().resolve() / ".jarvis-reminders.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("[]\n", encoding="utf-8")

    def _load(self) -> list[dict[str, Any]]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, reminders: list[dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(reminders, indent=2) + "\n", encoding="utf-8")

    def execute(self, payload: dict[str, object]) -> dict[str, object]:
        action = str(payload["action"])
        reminders = self._load()

        if action == "add":
            title = str(payload.get("title", "")).strip()
            due = str(payload.get("due", "")).strip()
            if not title:
                raise ValueError("Reminder title is required")
            item = {
                "title": title,
                "due": due,
                "created_at": datetime.now().astimezone().replace(microsecond=0).isoformat(),
            }
            reminders.append(item)
            self._save(reminders)
            return {"status": "stored", "reminder": item}

        if action == "list":
            return {"items": reminders[-20:]}

        raise ValueError(f"Unsupported reminders action: {action}")
