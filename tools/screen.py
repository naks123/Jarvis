from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .base import Tool, ToolSpec


class ScreenCaptureTool(Tool):
    spec = ToolSpec(
        name="screen_capture",
        description="Capture the current screen to a local image file for later analysis by a vision-capable model.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["capture_screen"]},
            },
            "required": ["action"],
        },
        output_schema={"type": "object"},
    )

    def execute(self, payload: dict[str, str]) -> dict[str, str]:
        output_path = Path(tempfile.gettempdir()) / "jarvis-screen-capture.png"
        subprocess.run(["screencapture", "-x", str(output_path)], check=False)
        return {"status": "captured", "path": str(output_path)}

