from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

from jarvis_system.config import ModelConfig


class ModelAdapter(ABC):
    provider_name: str = "unknown"

    @abstractmethod
    def generate_structured(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class ClaudeCliModel(ModelAdapter):
    provider_name = "claude-cli"

    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        args = [
            "claude",
            "-p",
            "--tools",
            "",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema),
            "--system-prompt",
            system_prompt,
            "--model",
            self.config.claude_model,
            "--effort",
            self.config.claude_effort,
            user_prompt,
        ]
        result = subprocess.run(args, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Claude CLI call failed")
        payload = json.loads(result.stdout)
        if "structured_output" in payload:
            return payload["structured_output"]
        return payload


class OpenAIResponsesModel(ModelAdapter):
    provider_name = "openai"

    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.config.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")

        request_body = {
            "model": self.config.openai_model,
            "input": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "jarvis_agent_schema",
                    "schema": schema,
                    "strict": True,
                }
            },
        }
        request = urllib.request.Request(
            "https://api.openai.com/v1/responses",
            data=json.dumps(request_body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.openai_api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"OpenAI request failed: {detail}") from exc

        if isinstance(payload.get("output_text"), str) and payload["output_text"].strip():
            return json.loads(payload["output_text"])

        for item in payload.get("output", []):
            if item.get("type") != "message":
                continue
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    return json.loads(content.get("text", "{}"))
        raise RuntimeError("OpenAI response did not contain structured output text")


class OllamaModel(ModelAdapter):
    provider_name = "ollama"

    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        prompt = (
            f"{system_prompt}\n\n"
            f"You must return JSON matching this schema exactly:\n{json.dumps(schema)}\n\n"
            f"User prompt:\n{user_prompt}"
        )
        request = urllib.request.Request(
            f"{self.config.ollama_base_url.rstrip('/')}/api/generate",
            data=json.dumps(
                {
                    "model": self.config.ollama_model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Ollama request failed: {exc}") from exc

        return json.loads(payload.get("response", "{}"))


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


def _tokenize(text: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(text)}


def _extract_block(text: str, marker: str) -> str:
    if marker not in text:
        return ""
    start = text.index(marker) + len(marker)
    while start < len(text) and text[start] not in "[{":
        start += 1
    if start >= len(text):
        return ""

    opening = text[start]
    closing = "]" if opening == "[" else "}"
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return ""


def _extract_goal(user_prompt: str) -> str:
    match = re.search(r"Goal:\n(.*?)(?:\n\n|$)", user_prompt, flags=re.DOTALL)
    return match.group(1).strip() if match else user_prompt.strip()


def _extract_tools(user_prompt: str) -> list[dict[str, Any]]:
    block = _extract_block(user_prompt, "Available tools:\n")
    if not block:
        return []
    try:
        payload = json.loads(block)
    except json.JSONDecodeError:
        return []
    return payload if isinstance(payload, list) else []


def _extract_json_array(user_prompt: str, marker: str) -> list[Any]:
    block = _extract_block(user_prompt, marker)
    if not block:
        return []
    try:
        payload = json.loads(block)
    except json.JSONDecodeError:
        return []
    return payload if isinstance(payload, list) else []


def _tool_score(goal: str, tool: dict[str, Any]) -> int:
    goal_tokens = _tokenize(goal)
    if not goal_tokens:
        return 0
    tool_text = " ".join(
        [
            str(tool.get("name", "")),
            str(tool.get("description", "")),
            json.dumps(tool.get("input_schema", {})),
        ]
    )
    tool_tokens = _tokenize(tool_text)
    score = len(goal_tokens & tool_tokens)
    name = str(tool.get("name", ""))
    if name and name in goal.lower():
        score += 2
    return score


class HeuristicLocalModel(ModelAdapter):
    provider_name = "heuristic-local"

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        del system_prompt
        if "steps" in schema.get("properties", {}):
            return self._plan(user_prompt)
        return self._decide(user_prompt)

    def _plan(self, user_prompt: str) -> dict[str, Any]:
        goal = _extract_goal(user_prompt)
        tools = sorted(_extract_tools(user_prompt), key=lambda item: _tool_score(goal, item), reverse=True)
        steps: list[dict[str, Any]] = [
            {
                "step": "Recall relevant memory, recent activity, and constraints.",
                "rationale": "Ground execution in the user's history before acting.",
                "parallelizable": False,
            }
        ]

        if tools and _tool_score(goal, tools[0]) > 0:
            steps.append(
                {
                    "step": f"Use {tools[0]['name']} to gather or change the environment needed for the goal.",
                    "rationale": "The top-ranked tool best matches the requested action.",
                    "parallelizable": False,
                }
            )

        if any(token in goal.lower() for token in ("save", "write", "file", "document")):
            steps.append(
                {
                    "step": "Persist the important result into a file or structured memory once the answer is ready.",
                    "rationale": "The user asked for durable output rather than a transient reply.",
                    "parallelizable": False,
                }
            )

        steps.append(
            {
                "step": "Return a concise Jarvis-style response and store any durable facts or decisions.",
                "rationale": "Close the loop with both communication and memory.",
                "parallelizable": False,
            }
        )
        return {"steps": steps[:4]}

    def _decide(self, user_prompt: str) -> dict[str, Any]:
        goal = _extract_goal(user_prompt)
        tools = sorted(_extract_tools(user_prompt), key=lambda item: _tool_score(goal, item), reverse=True)
        previous_steps = _extract_json_array(user_prompt, "Previous steps:\n")
        observations = _extract_json_array(user_prompt, "Prior observations:\n")
        lowered = goal.lower()

        if any(phrase in lowered for phrase in ("do not use any tools", "without tools", "no tools")):
            return {
                "thought": "The user asked for a direct response without acting.",
                "done": True,
                "need_tools": False,
                "actions": [],
                "final_response": self._compose_direct_response(goal, observations),
                "memory_writes": [],
            }

        if observations:
            return {
                "thought": "I have observations to synthesize into the final response.",
                "done": True,
                "need_tools": False,
                "actions": [],
                "final_response": self._compose_observation_response(goal, observations),
                "memory_writes": self._memory_writes_for_goal(goal),
            }

        tool_actions = self._choose_actions(goal, tools, previous_steps)
        if tool_actions:
            return {
                "thought": "I should gather evidence through the most relevant tool before responding.",
                "done": False,
                "need_tools": True,
                "actions": tool_actions,
                "final_response": "",
                "memory_writes": [],
            }

        return {
            "thought": "No tool is strongly indicated, so I should answer directly from the retrieved context.",
            "done": True,
            "need_tools": False,
            "actions": [],
            "final_response": self._compose_direct_response(goal, observations),
            "memory_writes": self._memory_writes_for_goal(goal),
        }

    def _choose_actions(
        self,
        goal: str,
        tools: list[dict[str, Any]],
        previous_steps: list[Any],
    ) -> list[dict[str, Any]]:
        del previous_steps
        lowered = goal.lower()
        tool_names = {tool["name"]: tool for tool in tools}

        if "screen" in lowered or "screenshot" in lowered:
            if "screen_capture" in tool_names:
                return [{"tool": "screen_capture", "input": {"action": "capture_screen"}}]

        if any(token in lowered for token in ("browser", "website", "url")):
            if "browser_automation" in tool_names:
                url_match = re.search(r"https?://\S+", goal)
                if url_match:
                    return [{"tool": "browser_automation", "input": {"action": "extract_text", "url": url_match.group(0)}}]

        if any(token in lowered for token in ("research", "search web", "latest", "news")):
            if "web_search" in tool_names:
                return [{"tool": "web_search", "input": {"query": goal, "limit": 5}}]

        if "weather" in lowered and "weather_lookup" in tool_names:
            location_match = re.search(r"weather(?:\s+(?:in|for)\s+)?(.+)?$", goal, flags=re.IGNORECASE)
            location = (location_match.group(1) or "").strip(" .") if location_match else ""
            return [{"tool": "weather_lookup", "input": {"location": location}}]

        if any(token in lowered for token in ("time", "date", "battery", "system status")) and "system_status" in tool_names:
            action = "summary"
            if "battery" in lowered:
                action = "battery"
            elif "date" in lowered:
                action = "date"
            elif "time" in lowered:
                action = "time"
            return [{"tool": "system_status", "input": {"action": action}}]

        if "clipboard" in lowered and "clipboard" in tool_names:
            if any(token in lowered for token in ("copy", "set", "write")):
                text_match = re.search(r"clipboard(?:\s+to)?\s+(.+)$", goal, flags=re.IGNORECASE)
                text = text_match.group(1).strip() if text_match else goal
                return [{"tool": "clipboard", "input": {"action": "set_text", "text": text}}]
            return [{"tool": "clipboard", "input": {"action": "get_text"}}]

        if any(token in lowered for token in ("remind me", "set a reminder", "add reminder", "reminder")) and "reminders" in tool_names:
            if any(token in lowered for token in ("list", "show")):
                return [{"tool": "reminders", "input": {"action": "list"}}]
            reminder_text = re.sub(r"^(remind me|set a reminder|add reminder)\s*", "", goal, flags=re.IGNORECASE).strip()
            return [{"tool": "reminders", "input": {"action": "add", "title": reminder_text or goal}}]

        if any(token in lowered for token in ("open ", "launch ", "focus ", "quit app")) and "app_control" in tool_names:
            for prefix, action in (("focus ", "focus_app"), ("quit ", "quit_app"), ("open ", "open_app"), ("launch ", "open_app")):
                if prefix in lowered:
                    target = goal.lower().split(prefix, 1)[1].strip().strip(".")
                    return [{"tool": "app_control", "input": {"action": action, "target": target.title()}}]

        if any(token in lowered for token in ("run ", "test ", "build ", "git ")) and "terminal" in tool_names:
            command = goal
            quoted = re.search(r"`([^`]+)`", goal)
            if quoted:
                command = quoted.group(1)
            return [{"tool": "terminal", "input": {"command": command, "cwd": "."}}]

        if any(token in lowered for token in ("file", "folder", "directory", "workspace", "repo")) and "filesystem" in tool_names:
            if any(token in lowered for token in ("find", "search", "locate")):
                query_match = re.search(
                    r"(?:find|search|locate)(?:\s+(?:my|this)\s+(?:workspace|repo|project|folder|directory))?(?:\s+for)?\s+(.+?)(?:\s+and\s+summarize.*)?$",
                    goal,
                    flags=re.IGNORECASE,
                )
                query = query_match.group(1).strip(" .") if query_match else goal
                return [{"tool": "filesystem", "input": {"action": "search", "query": query}}]
            return [{"tool": "filesystem", "input": {"action": "list", "path": "."}}]

        best_tool = next((tool for tool in tools if _tool_score(goal, tool) > 0), None)
        if best_tool:
            default_input = self._default_input_for_tool(best_tool["name"], goal)
            if default_input:
                return [{"tool": best_tool["name"], "input": default_input}]
        return []

    def _default_input_for_tool(self, name: str, goal: str) -> dict[str, Any] | None:
        if name == "web_search":
            return {"query": goal, "limit": 5}
        if name == "filesystem":
            return {"action": "search", "query": goal}
        if name == "terminal":
            return {"command": goal, "cwd": "."}
        if name == "screen_capture":
            return {"action": "capture_screen"}
        if name == "system_status":
            return {"action": "summary"}
        if name == "clipboard":
            return {"action": "get_text"}
        if name == "weather_lookup":
            return {"location": ""}
        return None

    def _compose_direct_response(self, goal: str, observations: list[Any]) -> str:
        del observations
        lowered = goal.lower()
        if "architecture" in lowered or "system" in lowered:
            return (
                "Jarvis is organized around a supervisor that recalls memory, plans multi-step work, and runs a ReAct-style executor over a dynamic tool registry. "
                "Under that layer, it keeps a SQLite episodic graph plus local semantic memory, then exposes the same state through voice hooks, the dashboard, and the CLI."
            )
        if "memory" in lowered:
            return (
                "Jarvis keeps short-term run context in working memory, stores durable facts and events in a temporal SQLite graph, and retrieves semantic matches from a persistent local vector fallback. "
                "That lets the agent ground each run before it acts and preserve outcomes after it finishes."
            )
        if "status" in lowered or "what can you do" in lowered:
            return (
                "I can plan goals, choose tools dynamically, execute filesystem, terminal, browser, app, weather, clipboard, reminder, and screenshot actions, then store the outcome in memory. "
                "The current build is local-first and already exposes that loop through the local assistant runtime."
            )
        return f"I understand the goal: {goal}. I am ready to act once a tool-backed step is required."

    def _compose_observation_response(self, goal: str, observations: list[Any]) -> str:
        last = observations[-1]
        result = last.get("result", {})
        summary = json.dumps(result, indent=2)[:600]
        return f"I investigated {goal}. Here is the most relevant result:\n{summary}"

    def _memory_writes_for_goal(self, goal: str) -> list[dict[str, Any]]:
        if not goal.lower().startswith("remember "):
            return []
        fact = goal.removeprefix("remember ").strip()
        return [
            {
                "entity": "user",
                "kind": "person",
                "category": "preference",
                "value": fact,
                "rationale": "Captured from an explicit remember request.",
            }
        ]


class FallbackModelAdapter(ModelAdapter):
    def __init__(self, adapters: list[ModelAdapter]) -> None:
        self.adapters = adapters
        self.provider_name = adapters[0].provider_name if adapters else "unknown"

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        errors: list[str] = []
        for adapter in self.adapters:
            try:
                result = adapter.generate_structured(system_prompt, user_prompt, schema)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{adapter.provider_name}: {exc}")
                continue
            self.provider_name = adapter.provider_name
            return result

        detail = "; ".join(errors) if errors else "No model adapters were configured"
        raise RuntimeError(f"All model adapters failed: {detail}")


def build_model_adapter(config: ModelConfig) -> ModelAdapter:
    provider = config.provider.lower()
    adapters: list[ModelAdapter] = []

    def add_provider(name: str) -> None:
        if name == "claude-cli" and shutil.which("claude"):
            adapters.append(ClaudeCliModel(config))
        elif name == "openai" and config.openai_api_key:
            adapters.append(OpenAIResponsesModel(config))
        elif name == "ollama":
            adapters.append(OllamaModel(config))

    add_provider(provider)
    for fallback in ("claude-cli", "ollama", "openai"):
        if fallback != provider:
            add_provider(fallback)

    adapters.append(HeuristicLocalModel())
    return FallbackModelAdapter(adapters)
