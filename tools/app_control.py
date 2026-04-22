from __future__ import annotations

import subprocess

from .base import Tool, ToolSpec


class AppControlTool(Tool):
    spec = ToolSpec(
        name="app_control",
        description="Open, focus, or quit desktop applications on macOS.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["open_app", "focus_app", "quit_app", "open_path"]},
                "target": {"type": "string"},
            },
            "required": ["action", "target"],
        },
        output_schema={"type": "object"},
    )

    def execute(self, payload: dict[str, str]) -> dict[str, str]:
        action = payload["action"]
        target = payload["target"]
        if action == "open_app":
            subprocess.run(["open", "-a", target], check=False)
        elif action == "focus_app":
            subprocess.run(["osascript", "-e", f'tell application "{target}" to activate'], check=False)
        elif action == "quit_app":
            subprocess.run(["osascript", "-e", f'tell application "{target}" to quit'], check=False)
        elif action == "open_path":
            subprocess.run(["open", target], check=False)
        else:
            raise ValueError(f"Unsupported app control action: {action}")
        return {"status": "ok", "action": action, "target": target}

