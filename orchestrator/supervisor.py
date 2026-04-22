from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from agent.models import build_model_adapter
from agent.runtime import ExecutorAgent
from agent.types import AgentRunResult, PlanStep
from memory.manager import MemoryManager, ShortTermMemory
from tools.registry import ToolRegistry
from voice.tts import VoiceAgent

from .logging import RunLogger
from .planner import PlannerAgent


class MemoryAgent:
    def __init__(self, memory: MemoryManager) -> None:
        self.memory = memory

    def recall(self, goal: str) -> dict[str, Any]:
        return self.memory.recall(goal)

    def store_event(self, **kwargs: Any) -> None:
        self.memory.store_event(**kwargs)

    def store_fact(self, **kwargs: Any) -> None:
        self.memory.store_fact(**kwargs)

    def close(self) -> None:
        self.memory.close()


class SupervisorAgent:
    def __init__(self, root: str, config: Any) -> None:
        configured_root = Path(getattr(config.agent, "root_path", root)).expanduser().resolve()
        self.root = str(configured_root)
        self.config = config
        self.model = build_model_adapter(config.model)
        self.tools = ToolRegistry(self.root, config)
        self.memory_manager = MemoryManager(config)
        self.memory_agent = MemoryAgent(self.memory_manager)
        self.planner = PlannerAgent(self.model)
        self.executor = ExecutorAgent(self.model, self.tools, self.memory_manager, config)
        self.voice_agent = VoiceAgent(config.voice)
        self.logger = RunLogger(config.agent.log_path)

    def run_goal(self, goal: str, speak_result: bool = False) -> AgentRunResult:
        run_id = str(uuid4())
        memory_context = self.memory_agent.recall(goal)
        short_term = ShortTermMemory(goal=goal)
        short_term.add_message("user", goal)
        self.logger.log(
            {
                "type": "run_start",
                "run_id": run_id,
                "goal": goal,
                "workspace_root": self.root,
                "configured_provider": self.config.model.provider,
            }
        )

        plan: list[PlanStep] = []
        if self.config.agent.planner_enabled and len(goal.split()) >= self.config.agent.planning_threshold:
            plan = self.planner.plan(goal, memory_context, self.tools.specs())

        result = self.executor.run(goal, plan, short_term, memory_context)
        result.run_id = run_id
        self.memory_agent.store_event(
            channel="jarvis-agent",
            event_type="goal_completed",
            subject=goal[:80],
            summary=result.final_response,
            detail=f"Plan length: {len(plan)} · workspace: {self.root}",
            metadata={"provider": result.model_provider, "run_id": run_id},
        )

        for step in result.steps:
            self.logger.log(
                {
                    "type": "step",
                    "run_id": run_id,
                    "goal": goal,
                    "step": step.step,
                    "thought": step.thought,
                    "actions": step.actions,
                    "observations": step.observations,
                }
            )

        self.logger.log(
            {
                "type": "run_end",
                "run_id": run_id,
                "goal": goal,
                "workspace_root": self.root,
                "model_provider": result.model_provider,
                "plan": [asdict(step) for step in plan],
                "step_count": len(result.steps),
                "final_response": result.final_response,
            }
        )

        if speak_result:
            self.voice_agent.speak(result.final_response)

        return result

    def close(self) -> None:
        self.memory_agent.close()
