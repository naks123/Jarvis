import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_system.clarvis import parse_hook_input, summarize_for_voice
from jarvis_system.memory import MemoryGraph


class ClarvisTests(unittest.TestCase):
    def test_parse_hook_input(self) -> None:
        payload = json.dumps(
            {
                "cwd": "/tmp/auth",
                "session_id": "sess-123",
                "last_assistant_message": "clarvis:[mode:development project:auth] Implemented JWT login successfully.",
            }
        )
        hook = parse_hook_input(payload)
        self.assertEqual(hook.cwd, "/tmp/auth")
        self.assertEqual(hook.session_id, "sess-123")

    def test_summary_completed(self) -> None:
        summary = summarize_for_voice(
            "clarvis:[mode:development project:auth] Implemented JWT login successfully.",
            "/tmp/auth",
            "development",
            "brief",
            "Sir,",
        )
        self.assertEqual(summary["status"], "completed")
        self.assertIn("completed project auth", summary["spoken"])

    def test_memory_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "memory.sqlite3"
            graph = MemoryGraph(db_path)
            graph.initialize()
            graph.add_fact(
                entity_name="Rajesh",
                entity_kind="person",
                category="preference",
                value="Prefers concise updates",
                source="manual",
            )
            graph.add_event(
                channel="claude-code",
                event_type="completed",
                subject="auth",
                summary="Sir, I have completed project auth.",
            )
            context = graph.search_context("auth")
            self.assertEqual(len(context["events"]), 1)
            graph.close()


if __name__ == "__main__":
    unittest.main()
