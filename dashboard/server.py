#!/usr/bin/env python3

from __future__ import annotations

from dataclasses import asdict
import json
import mimetypes
import os
import sys
from collections import Counter
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_system.config import ensure_parent_dir, load_config
from jarvis_system.memory import MemoryGraph
from orchestrator.logging import RunLogger
from orchestrator.supervisor import SupervisorAgent
from tools.registry import ToolRegistry
from voice.tts import VoiceAgent
from voice.stt import build_speech_to_text_provider

from assistant_state import AssistantHudState, compact_for_display, compact_for_voice, extract_action_feed


STATIC_DIR = Path(__file__).resolve().parent / "static"
HUD_STATE = AssistantHudState()


def iso_now() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def get_graph() -> tuple[MemoryGraph, Any]:
    config = load_config()
    db_path = ensure_parent_dir(config.memory.db_path)
    graph = MemoryGraph(db_path)
    graph.initialize()
    return graph, config


def build_supervisor(config: Any) -> SupervisorAgent:
    return SupervisorAgent(str(Path.home()), config)


def build_tools(config: Any) -> ToolRegistry:
    return ToolRegistry(str(Path(getattr(config.agent, "root_path", Path.home())).expanduser().resolve()), config)


def build_brief(graph: MemoryGraph, hours: int = 24) -> dict[str, Any]:
    recent = graph.recent_events(hours=hours, limit=80)
    if not recent:
        return {
            "headline": "No recent activity yet.",
            "attention": ["No urgent events are waiting."],
            "wins": [],
            "mix": {},
        }

    by_type = Counter(event["event_type"] for event in recent)
    errors = [event for event in recent if event["event_type"] == "error"]
    questions = [event for event in recent if event["event_type"] == "needs_input"]
    completed = [event for event in recent if event["event_type"] == "completed"]

    attention = []
    for event in errors[:3]:
        attention.append(f"Error on {event['subject']}: {event['summary']}")
    for event in questions[:3]:
        attention.append(f"Input needed on {event['subject']}: {event['summary']}")
    if not attention:
        attention.append("No urgent actions waiting.")

    wins = [event["summary"] for event in completed[:3]]
    return {
        "headline": f"{len(recent)} memory event(s) in the last {hours} hours.",
        "attention": attention,
        "wins": wins,
        "mix": dict(by_type),
    }


def build_recent_runs(config: Any, limit: int = 8) -> list[dict[str, Any]]:
    logger = RunLogger(config.agent.log_path)
    records = logger.read_recent(limit=500)
    grouped: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for record in records:
        run_id = str(record.get("run_id", "")).strip()
        if not run_id:
            continue
        if run_id not in grouped:
            grouped[run_id] = {
                "runId": run_id,
                "goal": record.get("goal", ""),
                "workspaceRoot": record.get("workspace_root", config.agent.root_path),
                "configuredProvider": record.get("configured_provider", config.model.provider),
                "modelProvider": record.get("model_provider", ""),
                "startedAt": record.get("logged_at", ""),
                "endedAt": "",
                "stepCount": 0,
                "steps": [],
                "finalResponse": "",
            }
            order.append(run_id)

        run = grouped[run_id]
        event_type = record.get("type")
        if event_type == "run_start":
            run["goal"] = record.get("goal", run["goal"])
            run["workspaceRoot"] = record.get("workspace_root", run["workspaceRoot"])
            run["configuredProvider"] = record.get("configured_provider", run["configuredProvider"])
            run["startedAt"] = record.get("logged_at", run["startedAt"])
        elif event_type == "step":
            run["stepCount"] = max(run["stepCount"], int(record.get("step", 0) or 0))
        elif event_type == "run_end":
            run["modelProvider"] = record.get("model_provider", run["modelProvider"])
            run["endedAt"] = record.get("logged_at", "")
            run["stepCount"] = int(record.get("step_count", run["stepCount"]) or 0)
            run["finalResponse"] = record.get("final_response", "")

    recent = [grouped[run_id] for run_id in order][-limit:]
    recent.reverse()
    return recent


def serialize_result(result: Any) -> dict[str, Any]:
    display_response = compact_for_display(result.final_response)
    spoken_response = compact_for_voice(result.final_response)
    action_feed = extract_action_feed(result)
    return {
        "runId": result.run_id,
        "goal": result.goal,
        "plan": [asdict(step) for step in result.plan],
        "steps": [asdict(step) for step in result.steps],
        "displayResponse": display_response,
        "spokenResponse": spoken_response or display_response,
        "fullResponse": result.final_response,
        "actionFeed": action_feed,
        "modelProvider": result.model_provider,
    }


def service_result(
    *,
    service: str,
    goal: str,
    display_response: str,
    spoken_response: str | None = None,
    action_feed: list[dict[str, str]] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spoken = spoken_response or compact_for_voice(display_response) or display_response
    return {
        "service": service,
        "goal": goal,
        "displayResponse": compact_for_display(display_response),
        "spokenResponse": spoken,
        "fullResponse": display_response,
        "actionFeed": action_feed or [],
        "meta": meta or {},
        "modelProvider": "service-layer",
    }


def unique_paths(matches: list[str], limit: int = 5) -> list[str]:
    seen: list[str] = []
    for line in matches:
        path = line.split(":", 1)[0].strip()
        if path and path not in seen:
            seen.append(path)
        if len(seen) >= limit:
            break
    return seen


def run_service(config: Any, payload: dict[str, Any]) -> dict[str, Any]:
    service = str(payload.get("service", "")).strip()
    if not service:
        raise ValueError("Missing service")

    tools = build_tools(config)
    if service == "brief":
        graph, _ = get_graph()
        try:
            brief = build_brief(graph)
        finally:
            graph.close()

        attention = brief["attention"][0] if brief["attention"] else "No urgent actions waiting."
        wins = brief["wins"][0] if brief["wins"] else "No recent wins yet."
        display = f"{brief['headline']}\nAttention: {attention}\nRecent win: {wins}"
        return service_result(
            service="brief",
            goal="Give me my brief",
            display_response=display,
            spoken_response=f"{brief['headline']} Attention: {attention}. Recent win: {wins}.",
            action_feed=[{"label": "Brief", "detail": "Reviewing recent memory and assistant activity"}],
        )

    if service == "find":
        query = str(payload.get("query", "")).strip()
        if not query:
            raise ValueError("Missing search query")
        result = tools.execute("filesystem", {"action": "search", "query": query})
        matches = result.get("matches", [])
        if not matches:
            display = f"I could not find anything obvious for {query}."
        else:
            paths = unique_paths([str(item) for item in matches], limit=4)
            bullets = "\n".join(f"- {path}" for path in paths)
            display = f"I found {len(paths)} likely matches for {query}:\n{bullets}"
        return service_result(
            service="find",
            goal=f"Find {query}",
            display_response=display,
            action_feed=[{"label": "Files", "detail": f"Searching your computer for {query}"}],
            meta={"query": query, "matches": matches[:10]},
        )

    if service == "research":
        query = str(payload.get("query", "")).strip()
        if not query:
            raise ValueError("Missing research topic")
        try:
            result = tools.execute("web_search", {"query": query, "limit": 4})
            findings = [str(item) for item in result.get("results", [])][:4]
            if findings:
                lines = "\n".join(f"- {item}" for item in findings)
                display = f"Top live results for {query}:\n{lines}"
                spoken = f"Here are the top live results for {query}. {'. '.join(findings[:2])}."
            else:
                display = f"I could not find strong live results for {query}."
                spoken = display
        except Exception as exc:  # noqa: BLE001
            display = f"Live research is unavailable right now for {query}. {exc}"
            spoken = display
            findings = []

        return service_result(
            service="research",
            goal=f"Research {query}",
            display_response=display,
            spoken_response=spoken,
            action_feed=[{"label": "Research", "detail": f"Looking up {query} on the web"}],
            meta={"query": query, "results": findings},
        )

    if service == "open_app":
        app_name = str(payload.get("appName", "")).strip()
        if not app_name:
            raise ValueError("Missing app name")
        tools.execute("app_control", {"action": "open_app", "target": app_name})
        display = f"{app_name} is opening."
        return service_result(
            service="open_app",
            goal=f"Open {app_name}",
            display_response=display,
            action_feed=[{"label": "Apps", "detail": f"Opening {app_name}"}],
            meta={"appName": app_name},
        )

    if service == "reminder":
        title = str(payload.get("title", "")).strip()
        due = str(payload.get("due", "")).strip()
        if not title:
            raise ValueError("Missing reminder")
        result = tools.execute("reminders", {"action": "add", "title": title, "due": due})
        reminder = result.get("reminder", {})
        display = f"I'll remember: {title}." + (f" Due: {due}." if due else "")
        return service_result(
            service="reminder",
            goal=f"Remember {title}",
            display_response=display,
            action_feed=[{"label": "Reminders", "detail": f"Saving reminder: {title}"}],
            meta={"reminder": reminder},
        )

    raise ValueError(f"Unsupported service: {service}")


def dashboard_payload() -> dict[str, Any]:
    graph, config = get_graph()
    try:
        return {
            "generatedAt": iso_now(),
            "config": {
                "voice": {
                    "provider": config.voice.provider,
                    "enabled": config.voice.enabled,
                    "voice": config.voice.voice,
                    "defaultSpokenResponses": config.voice.default_spoken_responses,
                },
                "speechInput": {
                    "provider": config.speech_input.provider,
                    "wakeWord": config.speech_input.wake_word,
                    "continuousListening": config.speech_input.continuous_listening,
                    "openaiModel": config.speech_input.openai_model,
                    "silenceMs": config.speech_input.silence_ms,
                    "maxRecordingMs": config.speech_input.max_recording_ms,
                },
                "agent": {
                    "configuredProvider": config.model.provider,
                    "workspaceRoot": config.agent.root_path,
                },
            },
            "stats": graph.stats(),
            "brief": build_brief(graph),
            "recentEvents": graph.recent_events(hours=72, limit=14),
            "recentRuns": build_recent_runs(config),
            "assistant": HUD_STATE.snapshot(),
        }
    finally:
        graph.close()


class JarvisHudHandler(BaseHTTPRequestHandler):
    server_version = "JarvisHud/0.2"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _audio(self, status: int, payload: bytes, mime_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _serve_file(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = file_path.read_bytes()
        mime, _ = mimetypes.guess_type(str(file_path))
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._serve_file(STATIC_DIR / "index.html")
            return
        if parsed.path == "/api/health":
            self._json(HTTPStatus.OK, {"ok": True, "generatedAt": iso_now(), "assistant": HUD_STATE.snapshot()})
            return
        if parsed.path == "/api/dashboard" or parsed.path == "/api/assistant/state":
            self._json(HTTPStatus.OK, dashboard_payload())
            return
        if parsed.path == "/api/search":
            query = parse_qs(parsed.query).get("q", [""])[0].strip()
            graph, _ = get_graph()
            try:
                self._json(HTTPStatus.OK, {"query": query, "results": graph.search_context(query or "", limit=10)})
            finally:
                graph.close()
            return
        if parsed.path == "/api/timeline":
            subject = parse_qs(parsed.query).get("subject", [""])[0].strip()
            graph, _ = get_graph()
            try:
                self._json(HTTPStatus.OK, {"subject": subject, "items": graph.timeline(subject or "", limit=30)})
            finally:
                graph.close()
            return
        if parsed.path.startswith("/static/"):
            relative = parsed.path.removeprefix("/static/")
            self._serve_file(STATIC_DIR / relative)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length else b"{}"
        payload: dict[str, Any] = {}
        if parsed.path != "/api/assistant/transcribe":
            payload = json.loads(raw_body or b"{}")

        if parsed.path == "/api/assistant/transcribe":
            config = load_config()
            provider = build_speech_to_text_provider(config)
            content_type = self.headers.get("Content-Type", "audio/webm")
            filename = self.headers.get("X-Filename", "speech.webm")

            if provider.provider == "browser":
                self._json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": "Server transcription is disabled. Set [speech_input] provider = \"openai\" and configure OPENAI_API_KEY.",
                        "provider": provider.provider,
                    },
                )
                return

            try:
                HUD_STATE.set_mode("transcribing")
                transcript = provider.transcribe_audio(raw_body, filename=filename, mime_type=content_type)
            except Exception as exc:  # noqa: BLE001
                HUD_STATE.error(str(exc))
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc), "assistant": HUD_STATE.snapshot()})
                return

            self._json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "transcript": transcript,
                    "provider": provider.provider,
                    "assistant": HUD_STATE.snapshot(),
                },
            )
            return

        if parsed.path == "/api/assistant/mode":
            HUD_STATE.set_mode(str(payload.get("mode", "idle")), str(payload.get("partialTranscript", "")))
            self._json(HTTPStatus.OK, {"ok": True, "assistant": HUD_STATE.snapshot()})
            return

        if parsed.path == "/api/assistant/command":
            config = load_config()
            transcript = str(payload.get("transcript", "")).strip()
            if not transcript:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Missing transcript"})
                return

            HUD_STATE.heard(transcript)
            supervisor = build_supervisor(config)
            try:
                result = supervisor.run_goal(transcript, speak_result=False)
            except Exception as exc:  # noqa: BLE001
                HUD_STATE.error(str(exc))
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc), "assistant": HUD_STATE.snapshot()})
                return
            finally:
                supervisor.close()

            serialized = serialize_result(result)
            HUD_STATE.reply(serialized["displayResponse"], serialized["spokenResponse"], serialized["actionFeed"])
            self._json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "result": serialized,
                    "assistant": HUD_STATE.snapshot(),
                },
            )
            return

        if parsed.path == "/api/service":
            config = load_config()
            try:
                result = run_service(config, payload)
            except Exception as exc:  # noqa: BLE001
                HUD_STATE.error(str(exc))
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc), "assistant": HUD_STATE.snapshot()})
                return

            HUD_STATE.reply(result["displayResponse"], result["spokenResponse"], result["actionFeed"])

            graph, _ = get_graph()
            try:
                graph.add_event(
                    channel="assistant-service",
                    event_type="completed",
                    subject=result["service"],
                    summary=result["displayResponse"],
                    detail=result["goal"],
                    metadata=result.get("meta", {}),
                )
            finally:
                graph.close()

            self._json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "result": result,
                    "assistant": HUD_STATE.snapshot(),
                },
            )
            return

        if parsed.path == "/api/assistant/tts":
            config = load_config()
            text = str(payload.get("text", "")).strip()
            if not text:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Missing text"})
                return

            voice_agent = VoiceAgent(config.voice)
            try:
                HUD_STATE.speaking()
                speech = voice_agent.synthesize(text)
                self._audio(HTTPStatus.OK, speech.audio_bytes, speech.mime_type)
            except Exception as exc:  # noqa: BLE001
                HUD_STATE.error(str(exc))
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if parsed.path == "/api/assistant/tts-finished":
            HUD_STATE.stopped_speaking()
            self._json(HTTPStatus.OK, {"ok": True, "assistant": HUD_STATE.snapshot()})
            return

        graph, _ = get_graph()
        try:
            if parsed.path == "/api/fact":
                entity = str(payload.get("entity", "")).strip()
                kind = str(payload.get("kind", "")).strip()
                category = str(payload.get("category", "")).strip()
                value = str(payload.get("value", "")).strip()
                rationale = str(payload.get("rationale", "")).strip()
                if not all((entity, kind, category, value)):
                    raise ValueError("entity, kind, category, and value are required")
                graph.add_fact(entity, kind, category, value, source="assistant-hud", rationale=rationale)
                graph.add_event(
                    channel="assistant-hud",
                    event_type="memory_update",
                    subject=entity,
                    summary=f"Stored {category} for {entity}",
                    detail=value,
                )
                self._json(HTTPStatus.OK, {"ok": True})
                return
        except Exception as exc:  # noqa: BLE001
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        finally:
            graph.close()

        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    host = os.environ.get("JARVIS_DASHBOARD_HOST", "127.0.0.1")
    port = int(os.environ.get("JARVIS_DASHBOARD_PORT", "8767"))
    server = ThreadingHTTPServer((host, port), JarvisHudHandler)
    print(f"Jarvis assistant HUD listening on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
