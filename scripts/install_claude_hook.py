#!/usr/bin/env python3

from __future__ import annotations

import json
from pathlib import Path


SETTINGS_PATH = Path.home() / ".claude" / "settings.json"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOOK_COMMAND = f"python3 {PROJECT_ROOT}/scripts/clarvis_hook.py"


def main() -> int:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    if SETTINGS_PATH.exists():
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8") or "{}")
    else:
        data = {}

    hooks = data.setdefault("hooks", {})
    stop_hooks = hooks.setdefault("Stop", [])

    command_entry = {
        "matcher": "",
        "hooks": [
            {
                "type": "command",
                "command": f"cat | {HOOK_COMMAND}",
            }
        ],
    }

    already_present = any(
        isinstance(entry, dict)
        and entry.get("matcher", "") == ""
        and any(hook.get("command", "").endswith("scripts/clarvis_hook.py") for hook in entry.get("hooks", []))
        for entry in stop_hooks
    )
    if not already_present:
        stop_hooks.append(command_entry)

    SETTINGS_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Installed Claude Code Stop hook in {SETTINGS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
