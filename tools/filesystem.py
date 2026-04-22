from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .base import Tool, ToolSpec


class FileSystemTool(Tool):
    spec = ToolSpec(
        name="filesystem",
        description="Read, write, search, list, append, and edit local files in the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["read", "write", "append", "list", "search", "replace"]},
                "path": {"type": "string"},
                "content": {"type": "string"},
                "query": {"type": "string"},
                "replacement": {"type": "string"},
            },
            "required": ["action"],
        },
        output_schema={"type": "object"},
    )

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _resolve(self, raw_path: str) -> Path:
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = self.root / path
        path = path.resolve()
        if self.root not in path.parents and path != self.root:
            raise ValueError("Path is outside the workspace root")
        return path

    def execute(self, payload: dict[str, str]) -> dict[str, str | list[str]]:
        action = payload["action"]
        if action == "read":
            path = self._resolve(payload["path"])
            return {"path": str(path), "content": path.read_text(encoding="utf-8")}

        if action == "write":
            path = self._resolve(payload["path"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload.get("content", ""), encoding="utf-8")
            return {"path": str(path), "status": "written"}

        if action == "append":
            path = self._resolve(payload["path"])
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(payload.get("content", ""))
            return {"path": str(path), "status": "appended"}

        if action == "list":
            path = self._resolve(payload.get("path", "."))
            items = [str(item) for item in sorted(path.iterdir())[:100]]
            return {"path": str(path), "items": items}

        if action == "search":
            query = payload.get("query", "")
            try:
                result = subprocess.run(
                    [
                        "rg",
                        "-n",
                        "--max-count",
                        "20",
                        "--max-filesize",
                        "2M",
                        query,
                        str(self.root),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                return {"query": query, "matches": result.stdout.splitlines()}
            except subprocess.TimeoutExpired:
                return {"query": query, "error": "Filesystem search timed out before finishing"}

        if action == "replace":
            path = self._resolve(payload["path"])
            content = path.read_text(encoding="utf-8")
            query = payload.get("query", "")
            replacement = payload.get("replacement", "")
            updated = re.sub(query, replacement, content)
            path.write_text(updated, encoding="utf-8")
            return {"path": str(path), "status": "updated"}

        raise ValueError(f"Unsupported filesystem action: {action}")
