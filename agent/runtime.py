from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from agent.types import ActionSpec, AgentDecision, AgentRunResult, AgentStepRecord, PlanStep
from memory.manager import MemoryManager, ShortTermMemory
from tools.registry import ToolRegistry


DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "thought": {"type": "string"},
        "done": {"type": "boolean"},
        "need_tools": {"type": "boolean"},
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string"},
                    "input": {"type": "object"},
                },
                "required": ["tool", "input"],
            },
        },
        "final_response": {"type": "string"},
        "memory_writes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "entity": {"type": "string"},
                    "kind": {"type": "string"},
                    "category": {"type": "string"},
                    "value": {"type": "string"},
                    "rationale": {"type": "string"},
                },
                "required": ["entity", "kind", "category", "value"],
            },
        },
    },
    "required": ["thought", "done", "need_tools", "actions", "final_response", "memory_writes"],
}


class ExecutorAgent:
    def __init__(self, model: Any, tools: ToolRegistry, memory: MemoryManager, config: Any) -> None:
        self.model = model
        self.tools = tools
        self.memory = memory
        self.config = config

    def _system_prompt(self) -> str:
        return (
            "You are Jarvis, a highly intelligent, efficient, and slightly witty AI assistant.\n"
            "- Be concise and confident\n"
            "- Prioritize action over explanation\n"
            "- Anticipate user needs\n"
            "- Suggest next steps proactively\n"
            "- Use tools when beneficial\n"
            "- Remember user preferences over time\n"
            "- Handle multi-step tasks autonomously\n\n"
            "Use a ReAct loop internally: THOUGHT -> ACTION -> OBSERVATION -> REPEAT -> FINAL RESPONSE.\n"
            "You must choose tools dynamically from the available tool registry rather than relying on hardcoded commands.\n"
            "Return only structured JSON that matches the provided schema."
        )

    def _build_user_prompt(
        self,
        goal: str,
        plan: list[PlanStep],
        short_term: ShortTermMemory,
        memory_context: dict[str, Any],
        prior_steps: list[AgentStepRecord],
    ) -> str:
        return (
            f"Goal:\n{goal}\n\n"
            f"Plan:\n{json.dumps([asdict(step) for step in plan], indent=2)}\n\n"
            f"Retrieved memory:\n{json.dumps(memory_context, indent=2)}\n\n"
            f"Conversation so far:\n{json.dumps(short_term.messages, indent=2)}\n\n"
            f"Prior observations:\n{json.dumps(short_term.observations, indent=2)}\n\n"
            f"Previous steps:\n{json.dumps([asdict(step) for step in prior_steps], indent=2)}\n\n"
            f"Available tools:\n{json.dumps(self.tools.specs(), indent=2)}\n\n"
            "Decide the next best action. If the task is complete, set done=true and provide final_response."
        )

    def run(
        self,
        goal: str,
        plan: list[PlanStep],
        short_term: ShortTermMemory,
        memory_context: dict[str, Any],
    ) -> AgentRunResult:
        steps: list[AgentStepRecord] = []
        final_response = ""

        for step_index in range(1, self.config.agent.max_steps + 1):
            payload = self.model.generate_structured(
                self._system_prompt(),
                self._build_user_prompt(goal, plan, short_term, memory_context, steps),
                DECISION_SCHEMA,
            )
            decision = AgentDecision(
                thought=payload["thought"],
                done=payload["done"],
                need_tools=payload["need_tools"],
                actions=[ActionSpec(tool=item["tool"], input=item["input"]) for item in payload.get("actions", [])],
                final_response=payload.get("final_response", ""),
                memory_writes=payload.get("memory_writes", []),
            )

            observations: list[dict[str, Any]] = []
            actions_rendered = [asdict(action) for action in decision.actions]

            if decision.need_tools and decision.actions:
                for action in decision.actions[: self.config.agent.max_actions_per_step]:
                    attempts = 0
                    result: dict[str, Any] = {"error": "Tool execution did not start"}
                    while attempts < max(1, self.config.agent.tool_retry_count):
                        attempts += 1
                        try:
                            result = self.tools.execute(action.tool, action.input)
                        except Exception as exc:  # noqa: BLE001
                            result = {"error": str(exc), "attempt": attempts}
                        if "error" not in result:
                            break
                    observations.append({"tool": action.tool, "input": action.input, "result": result})
                    short_term.add_observation(observations[-1])

            for item in decision.memory_writes:
                self.memory.store_fact(
                    entity=item["entity"],
                    kind=item["kind"],
                    category=item["category"],
                    value=item["value"],
                    source="agent-runtime",
                    rationale=item.get("rationale", ""),
                )

            record = AgentStepRecord(
                step=step_index,
                thought=decision.thought,
                actions=actions_rendered,
                observations=observations,
            )
            steps.append(record)

            if decision.done:
                final_response = decision.final_response or "Task complete."
                break

            if not decision.need_tools and decision.final_response:
                final_response = decision.final_response
                break

        if not final_response:
            final_response = "I completed the available reasoning loop, but I need one more iteration or a clearer tool result to finish confidently."

        return AgentRunResult(
            run_id="",
            goal=goal,
            plan=plan,
            steps=steps,
            final_response=final_response,
            retrieved_memory=memory_context,
            model_provider=self.model.provider_name,
        )
