from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .base import Tool, ToolSpec


class SystemStatusTool(Tool):
    spec = ToolSpec(
        name="system_status",
        description="Get the local system time, date, battery, disk usage, and a concise machine status summary.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["time", "date", "battery", "disk", "summary"],
                }
            },
            "required": ["action"],
        },
        output_schema={"type": "object"},
    )

    def execute(self, payload: dict[str, object]) -> dict[str, object]:
        action = str(payload["action"])
        now = datetime.now().astimezone()

        if action == "time":
            return {"time": now.strftime("%I:%M %p"), "timezone": now.tzname()}

        if action == "date":
            return {"date": now.strftime("%A, %B %d, %Y")}

        if action == "battery":
            result = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, check=False)
            return {"battery": result.stdout.strip() or "Battery information unavailable"}

        if action == "disk":
            usage = shutil.disk_usage(str(Path.home()))
            return {
                "total_gb": round(usage.total / (1024**3), 1),
                "used_gb": round(usage.used / (1024**3), 1),
                "free_gb": round(usage.free / (1024**3), 1),
            }

        if action == "summary":
            battery = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, check=False)
            usage = shutil.disk_usage(str(Path.home()))
            return {
                "time": now.strftime("%I:%M %p"),
                "date": now.strftime("%A, %B %d"),
                "battery": battery.stdout.strip() or "Battery information unavailable",
                "free_gb": round(usage.free / (1024**3), 1),
            }

        raise ValueError(f"Unsupported system status action: {action}")
