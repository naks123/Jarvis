from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Entity:
    id: int
    name: str
    kind: str
    canonical_key: str


class MemoryGraph:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    def close(self) -> None:
        self.conn.close()

    def initialize(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS entities (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              name TEXT NOT NULL,
              kind TEXT NOT NULL,
              canonical_key TEXT NOT NULL UNIQUE,
              first_seen TEXT NOT NULL,
              last_seen TEXT NOT NULL,
              metadata_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS facts (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
              category TEXT NOT NULL,
              value TEXT NOT NULL,
              confidence REAL NOT NULL DEFAULT 1.0,
              source TEXT NOT NULL,
              rationale TEXT NOT NULL DEFAULT '',
              valid_from TEXT NOT NULL,
              valid_to TEXT,
              metadata_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS relations (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              subject_entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
              object_entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
              relation_type TEXT NOT NULL,
              source TEXT NOT NULL,
              valid_from TEXT NOT NULL,
              valid_to TEXT,
              metadata_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              channel TEXT NOT NULL,
              event_type TEXT NOT NULL,
              subject TEXT NOT NULL,
              summary TEXT NOT NULL,
              detail TEXT NOT NULL DEFAULT '',
              source_ref TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            """
        )
        self.conn.commit()

    def upsert_entity(self, name: str, kind: str, metadata: dict[str, Any] | None = None) -> Entity:
        canonical_key = f"{kind}:{name.strip().lower()}"
        now = now_iso()
        row = self.conn.execute(
            "SELECT * FROM entities WHERE canonical_key = ?",
            (canonical_key,),
        ).fetchone()
        if row:
            merged = json.loads(row["metadata_json"])
            if metadata:
                merged.update(metadata)
            self.conn.execute(
                "UPDATE entities SET last_seen = ?, metadata_json = ? WHERE id = ?",
                (now, json.dumps(merged), row["id"]),
            )
            self.conn.commit()
            return Entity(id=row["id"], name=row["name"], kind=row["kind"], canonical_key=row["canonical_key"])

        metadata_json = json.dumps(metadata or {})
        cursor = self.conn.execute(
            """
            INSERT INTO entities (name, kind, canonical_key, first_seen, last_seen, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name.strip(), kind, canonical_key, now, now, metadata_json),
        )
        self.conn.commit()
        return Entity(id=cursor.lastrowid, name=name.strip(), kind=kind, canonical_key=canonical_key)

    def add_fact(
        self,
        entity_name: str,
        entity_kind: str,
        category: str,
        value: str,
        source: str,
        rationale: str = "",
        confidence: float = 1.0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        entity = self.upsert_entity(entity_name, entity_kind)
        cursor = self.conn.execute(
            """
            INSERT INTO facts (entity_id, category, value, confidence, source, rationale, valid_from, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (entity.id, category, value, confidence, source, rationale, now_iso(), json.dumps(metadata or {})),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def add_relation(
        self,
        subject_name: str,
        subject_kind: str,
        relation_type: str,
        object_name: str,
        object_kind: str,
        source: str,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        subject = self.upsert_entity(subject_name, subject_kind)
        obj = self.upsert_entity(object_name, object_kind)
        cursor = self.conn.execute(
            """
            INSERT INTO relations (subject_entity_id, object_entity_id, relation_type, source, valid_from, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (subject.id, obj.id, relation_type, source, now_iso(), json.dumps(metadata or {})),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def add_event(
        self,
        channel: str,
        event_type: str,
        subject: str,
        summary: str,
        detail: str = "",
        source_ref: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO events (channel, event_type, subject, summary, detail, source_ref, created_at, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (channel, event_type, subject, summary, detail, source_ref, now_iso(), json.dumps(metadata or {})),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def search_context(self, query: str, limit: int = 8) -> dict[str, list[dict[str, Any]]]:
        like = f"%{query.lower()}%"
        entity_rows = self.conn.execute(
            """
            SELECT * FROM entities
            WHERE lower(name) LIKE ? OR lower(canonical_key) LIKE ?
            ORDER BY last_seen DESC
            LIMIT ?
            """,
            (like, like, limit),
        ).fetchall()

        fact_rows = self.conn.execute(
            """
            SELECT e.name AS entity_name, e.kind AS entity_kind, f.category, f.value, f.valid_from, f.source
            FROM facts f
            JOIN entities e ON e.id = f.entity_id
            WHERE lower(f.value) LIKE ? OR lower(f.category) LIKE ? OR lower(e.name) LIKE ?
            ORDER BY f.valid_from DESC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()

        event_rows = self.conn.execute(
            """
            SELECT channel, event_type, subject, summary, created_at
            FROM events
            WHERE lower(subject) LIKE ? OR lower(summary) LIKE ? OR lower(detail) LIKE ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()

        return {
            "entities": [dict(row) for row in entity_rows],
            "facts": [dict(row) for row in fact_rows],
            "events": [dict(row) for row in event_rows],
        }

    def timeline(self, subject: str, limit: int = 20) -> list[dict[str, Any]]:
        like = f"%{subject.lower()}%"
        rows = self.conn.execute(
            """
            SELECT 'event' AS item_type, created_at AS occurred_at, subject, summary AS body, channel
            FROM events
            WHERE lower(subject) LIKE ? OR lower(summary) LIKE ?
            UNION ALL
            SELECT 'fact' AS item_type, f.valid_from AS occurred_at, e.name AS subject, f.value AS body, f.category AS channel
            FROM facts f
            JOIN entities e ON e.id = f.entity_id
            WHERE lower(e.name) LIKE ? OR lower(f.value) LIKE ?
            ORDER BY occurred_at DESC
            LIMIT ?
            """,
            (like, like, like, like, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def recent_events(self, hours: int = 24, limit: int = 50) -> list[dict[str, Any]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(microsecond=0).isoformat()
        rows = self.conn.execute(
            """
            SELECT channel, event_type, subject, summary, created_at, metadata_json
            FROM events
            WHERE created_at >= ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (cutoff, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def stats(self) -> dict[str, int]:
        entity_count = self.conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
        fact_count = self.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
        relation_count = self.conn.execute("SELECT COUNT(*) FROM relations").fetchone()[0]
        event_count = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        return {
            "entities": int(entity_count),
            "facts": int(fact_count),
            "relations": int(relation_count),
            "events": int(event_count),
        }

    def recent_entities(self, limit: int = 12) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT id, name, kind, canonical_key, first_seen, last_seen, metadata_json
            FROM entities
            ORDER BY last_seen DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def recent_facts(self, limit: int = 12) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT e.name AS entity_name, e.kind AS entity_kind, f.category, f.value, f.source, f.valid_from
            FROM facts f
            JOIN entities e ON e.id = f.entity_id
            ORDER BY f.valid_from DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def recent_relations(self, limit: int = 12) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT s.name AS subject_name, s.kind AS subject_kind,
                   r.relation_type,
                   o.name AS object_name, o.kind AS object_kind,
                   r.source, r.valid_from
            FROM relations r
            JOIN entities s ON s.id = r.subject_entity_id
            JOIN entities o ON o.id = r.object_entity_id
            ORDER BY r.valid_from DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
