from __future__ import annotations

from typing import Any

from agent.models import ModelAdapter
from agent.types import PlanStep


PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "step": {"type": "string"},
                    "rationale": {"type": "string"},
                    "parallelizable": {"type": "boolean"},
                },
                "required": ["step", "rationale", "parallelizable"],
            },
        }
    },
    "required": ["steps"],
}


class PlannerAgent:
    def __init__(self, model: ModelAdapter) -> None:
        self.model = model

    def plan(self, goal: str, memory_context: dict[str, Any], tool_specs: list[dict[str, Any]]) -> list[PlanStep]:
        system_prompt = (
            "You are the Jarvis Planner Agent. Break the goal into clear actionable steps. "
            "Use memory context and available tools. Keep steps concrete and execution-oriented."
        )
        user_prompt = (
            f"Goal:\n{goal}\n\n"
            f"Relevant memory:\n{memory_context}\n\n"
            f"Available tools:\n{tool_specs}\n"
        )
        payload = self.model.generate_structured(system_prompt, user_prompt, PLAN_SCHEMA)
        return [PlanStep(**step) for step in payload.get("steps", [])]

