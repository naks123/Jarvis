from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ActionSpec:
    tool: str
    input: dict[str, Any]


@dataclass
class AgentDecision:
    thought: str
    done: bool
    need_tools: bool
    actions: list[ActionSpec] = field(default_factory=list)
    final_response: str = ""
    memory_writes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class AgentStepRecord:
    step: int
    thought: str
    actions: list[dict[str, Any]]
    observations: list[dict[str, Any]]


@dataclass
class PlanStep:
    step: str
    rationale: str = ""
    parallelizable: bool = False


@dataclass
class AgentRunResult:
    run_id: str
    goal: str
    plan: list[PlanStep]
    steps: list[AgentStepRecord]
    final_response: str
    retrieved_memory: dict[str, Any]
    model_provider: str
