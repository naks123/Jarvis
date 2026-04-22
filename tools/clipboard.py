from __future__ import annotations

import subprocess

from .base import Tool, ToolSpec


class ClipboardTool(Tool):
    spec = ToolSpec(
        name="clipboard",
        description="Read from or write text to the system clipboard.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get_text", "set_text"]},
                "text": {"type": "string"},
            },
            "required": ["action"],
        },
        output_schema={"type": "object"},
    )

    def execute(self, payload: dict[str, object]) -> dict[str, object]:
        action = str(payload["action"])
        if action == "get_text":
            result = subprocess.run(["pbpaste"], capture_output=True, text=True, check=False)
            return {"text": result.stdout}

        if action == "set_text":
            text = str(payload.get("text", ""))
            subprocess.run(["pbcopy"], input=text, text=True, check=False)
            return {"status": "ok", "length": len(text)}

        raise ValueError(f"Unsupported clipboard action: {action}")
