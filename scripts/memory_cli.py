#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_system.config import ensure_parent_dir, load_config
from jarvis_system.memory import MemoryGraph


def graph() -> MemoryGraph:
    config = load_config()
    db_path = ensure_parent_dir(config.memory.db_path)
    memory = MemoryGraph(db_path)
    memory.initialize()
    return memory


def cmd_init(_: argparse.Namespace) -> int:
    memory = graph()
    memory.close()
    print("Initialized Jarvis memory graph")
    return 0


def cmd_remember(args: argparse.Namespace) -> int:
    memory = graph()
    memory.add_fact(
        entity_name=args.entity,
        entity_kind=args.kind,
        category=args.category,
        value=args.value,
        source=args.source,
        rationale=args.rationale,
    )
    memory.close()
    print(f"Stored {args.category} for {args.entity}")
    return 0


def cmd_relate(args: argparse.Namespace) -> int:
    memory = graph()
    memory.add_relation(
        subject_name=args.subject,
        subject_kind=args.subject_kind,
        relation_type=args.relation,
        object_name=args.object,
        object_kind=args.object_kind,
        source=args.source,
    )
    memory.close()
    print(f"Linked {args.subject} -> {args.object} as {args.relation}")
    return 0


def cmd_event(args: argparse.Namespace) -> int:
    memory = graph()
    metadata = json.loads(args.metadata) if args.metadata else {}
    memory.add_event(
        channel=args.channel,
        event_type=args.event_type,
        subject=args.subject,
        summary=args.summary,
        detail=args.detail,
        source_ref=args.source_ref,
        metadata=metadata,
    )
    memory.close()
    print(f"Stored event {args.event_type} for {args.subject}")
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    memory = graph()
    context = memory.search_context(args.query)
    memory.close()
    print(json.dumps(context, indent=2))
    return 0


def cmd_timeline(args: argparse.Namespace) -> int:
    memory = graph()
    rows = memory.timeline(args.subject, limit=args.limit)
    memory.close()
    print(json.dumps(rows, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Jarvis temporal memory graph CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    init_parser = sub.add_parser("init")
    init_parser.set_defaults(func=cmd_init)

    remember = sub.add_parser("remember")
    remember.add_argument("--entity", required=True)
    remember.add_argument("--kind", required=True)
    remember.add_argument("--category", required=True)
    remember.add_argument("--value", required=True)
    remember.add_argument("--source", default="manual")
    remember.add_argument("--rationale", default="")
    remember.set_defaults(func=cmd_remember)

    relate = sub.add_parser("relate")
    relate.add_argument("--subject", required=True)
    relate.add_argument("--subject-kind", required=True)
    relate.add_argument("--relation", required=True)
    relate.add_argument("--object", required=True)
    relate.add_argument("--object-kind", required=True)
    relate.add_argument("--source", default="manual")
    relate.set_defaults(func=cmd_relate)

    event = sub.add_parser("event")
    event.add_argument("--channel", required=True)
    event.add_argument("--event-type", required=True)
    event.add_argument("--subject", required=True)
    event.add_argument("--summary", required=True)
    event.add_argument("--detail", default="")
    event.add_argument("--source-ref", default="")
    event.add_argument("--metadata", default="")
    event.set_defaults(func=cmd_event)

    context = sub.add_parser("context")
    context.add_argument("query")
    context.set_defaults(func=cmd_context)

    timeline = sub.add_parser("timeline")
    timeline.add_argument("subject")
    timeline.add_argument("--limit", type=int, default=20)
    timeline.set_defaults(func=cmd_timeline)

    return parser


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()
    raise SystemExit(args.func(args))
