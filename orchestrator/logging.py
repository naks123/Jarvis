from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from jarvis_system.config import ensure_parent_dir


class RunLogger:
    def __init__(self, path: str | Path) -> None:
        self.path = ensure_parent_dir(path)

    def log(self, payload: dict[str, Any]) -> None:
        record = {"logged_at": datetime.now().astimezone().replace(microsecond=0).isoformat(), **payload}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record))
            handle.write("\n")

    def read_recent(self, limit: int = 200) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()[-limit:]
        records: list[dict[str, Any]] = []
        for line in lines:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return records
