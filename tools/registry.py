from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_system.config import AppConfig

from .app_control import AppControlTool
from .base import Tool
from .browser import BrowserAutomationTool
from .clipboard import ClipboardTool
from .filesystem import FileSystemTool
from .reminders import RemindersTool
from .screen import ScreenCaptureTool
from .system_status import SystemStatusTool
from .terminal import TerminalTool
from .weather import WeatherTool
from .web_search import WebSearchTool


class ToolRegistry:
    def __init__(self, root: str | Path, config: AppConfig) -> None:
        self.root = Path(root).resolve()
        self.tools: dict[str, Tool] = {
            "filesystem": FileSystemTool(self.root),
            "terminal": TerminalTool(self.root),
            "app_control": AppControlTool(),
            "browser_automation": BrowserAutomationTool(config.browser),
            "web_search": WebSearchTool(config.search),
            "screen_capture": ScreenCaptureTool(),
            "weather_lookup": WeatherTool(),
            "clipboard": ClipboardTool(),
            "system_status": SystemStatusTool(),
            "reminders": RemindersTool(self.root),
        }

    def specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.spec.name,
                "description": tool.spec.description,
                "input_schema": tool.spec.input_schema,
                "output_schema": tool.spec.output_schema,
            }
            for tool in self.tools.values()
        ]

    def execute(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        if name not in self.tools:
            raise ValueError(f"Unknown tool: {name}")
        return self.tools[name].execute(payload)
