#!/usr/bin/env python3

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_system.clarvis import parse_hook_input, summarize_for_voice
from jarvis_system.config import ensure_parent_dir, load_config
from jarvis_system.memory import MemoryGraph
from jarvis_system.voice import speak


def main() -> int:
    raw = sys.stdin.read()
    hook = parse_hook_input(raw)
    if not hook.last_assistant_message.strip():
        return 0

    config = load_config()
    db_path = ensure_parent_dir(config.memory.db_path)
    graph = MemoryGraph(db_path)
    graph.initialize()

    default_mode = config.claude.default_mode
    mode_config = config.modes.get(default_mode, next(iter(config.modes.values())))
    summary = summarize_for_voice(
        hook.last_assistant_message,
        hook.cwd,
        default_mode,
        mode_config.style,
        config.voice.prefix,
    )

    actual_mode = summary["mode"]
    actual_style = config.modes.get(actual_mode, mode_config).style
    if actual_style != mode_config.style:
        summary = summarize_for_voice(
            hook.last_assistant_message,
            hook.cwd,
            default_mode,
            actual_style,
            config.voice.prefix,
        )

    graph.add_event(
        channel="claude-code",
        event_type=summary["status"],
        subject=summary["subject"],
        summary=summary["spoken"],
        detail=summary["detail"],
        source_ref=hook.session_id or hook.transcript_path,
        metadata={"mode": summary["mode"], "cwd": hook.cwd},
    )

    if hook.cwd:
        graph.upsert_entity(summary["subject"], "project" if summary["mode"] == "development" else "topic", {"cwd": hook.cwd})

    speak(summary["spoken"], config.voice)
    sys.stdout.write(raw)
    graph.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
