#!/usr/bin/env python3

from __future__ import annotations

from collections import Counter
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_system.config import ensure_parent_dir, load_config
from jarvis_system.memory import MemoryGraph


def main() -> int:
    config = load_config()
    graph = MemoryGraph(ensure_parent_dir(config.memory.db_path))
    graph.initialize()
    recent = graph.recent_events(hours=24, limit=100)
    graph.close()

    if not recent:
        print("No events in the last 24 hours.")
        return 0

    by_channel = Counter(event["channel"] for event in recent)
    by_type = Counter(event["event_type"] for event in recent)

    lines = ["# Morning Brief", ""]
    lines.append("## Activity Snapshot")
    for channel, count in by_channel.most_common():
        lines.append(f"- {channel}: {count} event(s)")

    lines.append("")
    lines.append("## Attention Needed")
    errors = [event for event in recent if event["event_type"] == "error"]
    needs_input = [event for event in recent if event["event_type"] == "needs_input"]
    completed = [event for event in recent if event["event_type"] == "completed"]

    if errors:
        for event in errors[:5]:
            lines.append(f"- Error: {event['subject']} — {event['summary']}")
    if needs_input:
        for event in needs_input[:5]:
            lines.append(f"- Needs input: {event['subject']} — {event['summary']}")
    if not errors and not needs_input:
        lines.append("- No urgent agent decisions waiting.")

    lines.append("")
    lines.append("## Recent Wins")
    if completed:
        for event in completed[:5]:
            lines.append(f"- {event['subject']}: {event['summary']}")
    else:
        lines.append("- No completions recorded yet.")

    lines.append("")
    lines.append("## Status Mix")
    for kind, count in by_type.most_common():
        lines.append(f"- {kind}: {count}")

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
