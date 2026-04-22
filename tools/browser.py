from __future__ import annotations

import importlib.util
import subprocess
import tempfile
from pathlib import Path

from jarvis_system.config import BrowserConfig

from .base import Tool, ToolSpec


class BrowserAutomationTool(Tool):
    spec = ToolSpec(
        name="browser_automation",
        description="Automate the browser with Playwright for navigation, screenshots, and page analysis. Falls back to opening a URL if Playwright is unavailable.",
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["open_url", "screenshot", "extract_text"]},
                "url": {"type": "string"},
            },
            "required": ["action"],
        },
        output_schema={"type": "object"},
    )

    def __init__(self, config: BrowserConfig) -> None:
        self.config = config

    def execute(self, payload: dict[str, str]) -> dict[str, str]:
        action = payload["action"]
        url = payload.get("url", "")
        has_playwright = importlib.util.find_spec("playwright") is not None

        if action == "open_url":
            if url:
                subprocess.run(["open", url], check=False)
            return {"status": "opened", "url": url}

        if action == "screenshot":
            if not has_playwright:
                return {"status": "unavailable", "reason": "Playwright is not installed"}
            output_path = Path(tempfile.gettempdir()) / "jarvis-playwright-shot.png"
            try:
                from playwright.sync_api import sync_playwright

                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(headless=self.config.headless)
                    page = browser.new_page()
                    page.goto(url, wait_until="networkidle")
                    page.screenshot(path=str(output_path), full_page=True)
                    title = page.title()
                    text_excerpt = page.locator("body").inner_text(timeout=3000)[:4000]
                    browser.close()
                return {
                    "status": "captured",
                    "url": url,
                    "path": str(output_path),
                    "title": title,
                    "text_excerpt": text_excerpt,
                }
            except Exception as exc:  # noqa: BLE001
                return {"status": "error", "error": str(exc), "url": url}

        if action == "extract_text":
            if not has_playwright:
                return {"status": "unavailable", "reason": "Playwright is not installed"}
            try:
                from playwright.sync_api import sync_playwright

                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(headless=self.config.headless)
                    page = browser.new_page()
                    page.goto(url, wait_until="domcontentloaded")
                    title = page.title()
                    text_excerpt = page.locator("body").inner_text(timeout=3000)[:6000]
                    browser.close()
                return {"status": "ok", "url": url, "title": title, "text_excerpt": text_excerpt}
            except Exception as exc:  # noqa: BLE001
                return {"status": "error", "error": str(exc), "url": url}

        raise ValueError(f"Unsupported browser action: {action}")
