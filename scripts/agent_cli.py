#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_system.config import load_config
from orchestrator.supervisor import SupervisorAgent


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a Jarvis OS goal through the agent runtime")
    parser.add_argument("goal")
    parser.add_argument("--speak", action="store_true")
    parser.add_argument("--root", help="Optional workspace root for file and terminal tools")
    args = parser.parse_args()

    config = load_config()
    if args.root:
        config.agent.root_path = str(Path(args.root).expanduser().resolve())
    supervisor = SupervisorAgent(PROJECT_ROOT, config)
    try:
        result = supervisor.run_goal(args.goal, speak_result=args.speak)
    finally:
        supervisor.close()

    print(
        json.dumps(
            {
                "run_id": result.run_id,
                "goal": result.goal,
                "workspace_root": config.agent.root_path,
                "plan": [asdict(step) for step in result.plan],
                "steps": [asdict(step) for step in result.steps],
                "final_response": result.final_response,
                "model_provider": result.model_provider,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
