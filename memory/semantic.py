from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")
VECTOR_SIZE = 256


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def hash_embed(text: str) -> list[float]:
    vector = [0.0] * VECTOR_SIZE
    for token in tokenize(text):
        index = hash(token) % VECTOR_SIZE
        vector[index] += 1.0
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass
class SemanticDocument:
    id: str
    text: str
    metadata: dict[str, Any]
    vector: list[float]


class LocalSemanticStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("[]\n", encoding="utf-8")

    def _load(self) -> list[SemanticDocument]:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return [
            SemanticDocument(
                id=item["id"],
                text=item["text"],
                metadata=item.get("metadata", {}),
                vector=item.get("vector", hash_embed(item["text"])),
            )
            for item in raw
        ]

    def _save(self, docs: list[SemanticDocument]) -> None:
        payload = [
            {"id": doc.id, "text": doc.text, "metadata": doc.metadata, "vector": doc.vector}
            for doc in docs
        ]
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def add(self, doc_id: str, text: str, metadata: dict[str, Any] | None = None) -> None:
        docs = self._load()
        docs = [doc for doc in docs if doc.id != doc_id]
        docs.append(SemanticDocument(doc_id, text, metadata or {}, hash_embed(text)))
        self._save(docs)

    def query(self, text: str, limit: int = 5) -> list[dict[str, Any]]:
        query_vector = hash_embed(text)
        ranked = sorted(
            (
                {
                    "id": doc.id,
                    "text": doc.text,
                    "metadata": doc.metadata,
                    "score": cosine(query_vector, doc.vector),
                }
                for doc in self._load()
            ),
            key=lambda item: item["score"],
            reverse=True,
        )
        return [item for item in ranked[:limit] if item["score"] > 0]

