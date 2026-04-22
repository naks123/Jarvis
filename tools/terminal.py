from __future__ import annotations

import subprocess
from pathlib import Path

from .base import Tool, ToolSpec


class TerminalTool(Tool):
    spec = ToolSpec(
        name="terminal",
        description="Run shell commands for inspection or automation inside a workspace directory.",
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "cwd": {"type": "string"},
                "timeout": {"type": "integer"},
            },
            "required": ["command"],
        },
        output_schema={"type": "object"},
    )

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _resolve_cwd(self, raw_cwd: str | Path) -> Path:
        cwd = Path(str(raw_cwd)).expanduser()
        if not cwd.is_absolute():
            cwd = self.root / cwd
        cwd = cwd.resolve()
        if cwd != self.root and self.root not in cwd.parents:
            raise ValueError("Terminal tool cwd must stay inside the configured workspace root")
        return cwd

    def execute(self, payload: dict[str, object]) -> dict[str, object]:
        cwd = self._resolve_cwd(payload.get("cwd", self.root))
        timeout = int(payload.get("timeout", 20))
        result = subprocess.run(
            str(payload["command"]),
            cwd=str(cwd),
            shell=True,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        return {
            "command": str(payload["command"]),
            "cwd": str(cwd),
            "returncode": result.returncode,
            "stdout": result.stdout[-4000:],
            "stderr": result.stderr[-4000:],
        }
