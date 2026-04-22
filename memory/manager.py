from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from jarvis_system.config import AppConfig, ensure_parent_dir
from jarvis_system.memory import MemoryGraph

from .semantic import LocalSemanticStore


@dataclass
class ShortTermMemory:
    goal: str
    messages: list[dict[str, str]] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)

    def add_message(self, role: str, content: str) -> None:
        self.messages.append({"role": role, "content": content})

    def add_observation(self, observation: dict[str, Any]) -> None:
        self.observations.append(observation)


class MemoryManager:
    def __init__(self, config: AppConfig) -> None:
        db_path = ensure_parent_dir(config.memory.db_path)
        self.graph = MemoryGraph(db_path)
        self.graph.initialize()
        semantic_path = Path(db_path).with_name("semantic_memory.json")
        self.semantic = LocalSemanticStore(semantic_path)
        self.semantic_backend = "local-hash"

    def close(self) -> None:
        self.graph.close()

    def recall(self, goal: str) -> dict[str, Any]:
        graph_context = self.graph.search_context(goal, limit=8)
        semantic_context = self.semantic.query(goal, limit=5)
        recent_events = self.graph.recent_events(hours=72, limit=12)
        return {
            "graph": graph_context,
            "semantic": semantic_context,
            "recent_events": recent_events,
            "semantic_backend": self.semantic_backend,
        }

    def store_fact(
        self,
        entity: str,
        kind: str,
        category: str,
        value: str,
        source: str,
        rationale: str = "",
    ) -> None:
        self.graph.add_fact(entity, kind, category, value, source=source, rationale=rationale)
        self.semantic.add(
            str(uuid4()),
            f"{entity} {kind} {category}: {value}",
            {"entity": entity, "kind": kind, "category": category, "source": source},
        )

    def store_event(
        self,
        channel: str,
        event_type: str,
        subject: str,
        summary: str,
        detail: str = "",
        source_ref: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.graph.add_event(channel, event_type, subject, summary, detail=detail, source_ref=source_ref, metadata=metadata)
        self.semantic.add(
            str(uuid4()),
            f"{subject} {event_type}: {summary} {detail}".strip(),
            {"channel": channel, "event_type": event_type, "subject": subject},
        )

    def store_relation(
        self,
        subject: str,
        subject_kind: str,
        relation: str,
        object_name: str,
        object_kind: str,
        source: str,
    ) -> None:
        self.graph.add_relation(subject, subject_kind, relation, object_name, object_kind, source)
        self.semantic.add(
            str(uuid4()),
            f"{subject} {relation} {object_name}",
            {"subject": subject, "relation": relation, "object": object_name, "source": source},
        )

