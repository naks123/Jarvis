from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .base import Tool, ToolSpec


class WeatherTool(Tool):
    spec = ToolSpec(
        name="weather_lookup",
        description="Look up the current weather and near-term forecast for a location using a lightweight web weather service.",
        input_schema={
            "type": "object",
            "properties": {
                "location": {"type": "string"},
            },
            "required": [],
        },
        output_schema={"type": "object"},
    )

    def execute(self, payload: dict[str, object]) -> dict[str, object]:
        location = str(payload.get("location", "")).strip()
        target = urllib.parse.quote(location) if location else ""
        url = f"https://wttr.in/{target}?format=j1"
        with urllib.request.urlopen(url, timeout=12) as response:
            report = json.loads(response.read().decode("utf-8"))

        current = (report.get("current_condition") or [{}])[0]
        nearest = (report.get("nearest_area") or [{}])[0]
        today = (report.get("weather") or [{}])[0]
        description = ((current.get("weatherDesc") or [{}])[0]).get("value", "")
        return {
            "location": ((nearest.get("areaName") or [{}])[0]).get("value", location or "current location"),
            "temperature_c": current.get("temp_C"),
            "temperature_f": current.get("temp_F"),
            "description": description,
            "feels_like_f": current.get("FeelsLikeF"),
            "humidity": current.get("humidity"),
            "wind_mph": current.get("windspeedMiles"),
            "today_max_f": today.get("maxtempF"),
            "today_min_f": today.get("mintempF"),
            "chance_of_rain": ((today.get("hourly") or [{}])[0]).get("chanceofrain"),
        }
