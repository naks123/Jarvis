from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from jarvis_system.config import SearchConfig

from .base import Tool, ToolSpec


class WebSearchTool(Tool):
    spec = ToolSpec(
        name="web_search",
        description="Search the web for fresh information using a configured search API or a lightweight DuckDuckGo fallback.",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        },
        output_schema={"type": "object"},
    )

    def __init__(self, config: SearchConfig) -> None:
        self.config = config

    def execute(self, payload: dict[str, object]) -> dict[str, object]:
        query = str(payload["query"])
        limit = int(payload.get("limit", 5))

        if self.config.endpoint and self.config.api_key:
            request = urllib.request.Request(
                self.config.endpoint,
                data=json.dumps({"query": query, "limit": limit}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.config.api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))

        url = f"https://duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
        with urllib.request.urlopen(url, timeout=20) as response:
            html = response.read().decode("utf-8", errors="ignore")

        matches = re.findall(r'class="result__a"[^>]*>(.*?)</a>', html)
        cleaned = [re.sub(r"<.*?>", "", item) for item in matches[:limit]]
        return {"query": query, "results": cleaned}

