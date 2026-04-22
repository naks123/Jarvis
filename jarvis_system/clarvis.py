from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


METADATA_RE = re.compile(r"clarvis:\[(.*?)\]", re.IGNORECASE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
ACRONYM_REPLACEMENTS = {
    "API": "A P I",
    "JWT": "J W T",
    "URL": "U R L",
    "HTTP": "H T T P",
    "HTTPS": "H T T P S",
    "SMS": "S M S",
    "JSON": "jason",
    "SQL": "sequel",
    "OAuth": "oh auth",
}


@dataclass
class ClarvisMetadata:
    mode: str | None = None
    project: str | None = None
    topic: str | None = None


@dataclass
class HookContext:
    cwd: str = ""
    session_id: str = ""
    transcript_path: str = ""
    last_assistant_message: str = ""


def parse_hook_input(raw: str) -> HookContext:
    payload = json.loads(raw or "{}")
    return HookContext(
        cwd=str(payload.get("cwd", "") or payload.get("working_directory", "")),
        session_id=str(payload.get("session_id", "")),
        transcript_path=str(payload.get("transcript_path", "") or payload.get("chat_transcript_path", "")),
        last_assistant_message=str(payload.get("last_assistant_message", "")),
    )


def clean_message(message: str) -> str:
    text = message.strip()
    text = METADATA_RE.sub("", text).strip()
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"[*#>-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_metadata(message: str) -> ClarvisMetadata:
    match = METADATA_RE.search(message)
    if not match:
        return ClarvisMetadata()

    metadata = ClarvisMetadata()
    for token in match.group(1).split():
        if ":" not in token:
            continue
        key, value = token.split(":", 1)
        if key == "mode":
            metadata.mode = value
        elif key == "project":
            metadata.project = value
        elif key == "topic":
            metadata.topic = value
    return metadata


def infer_mode(message: str, metadata: ClarvisMetadata, cwd: str, default_mode: str) -> str:
    if metadata.mode:
        return metadata.mode
    lowered = message.lower()
    if any(word in lowered for word in ("implement", "fix", "refactor", "test", "migration", "branch", "commit")):
        return "development"
    if any(word in lowered for word in ("research", "compare", "investigate", "analyze")):
        return "research"
    if any(word in lowered for word in ("write", "draft", "document", "summary")):
        return "writing"
    if cwd:
        return "development"
    return default_mode


def infer_subject(message: str, metadata: ClarvisMetadata, cwd: str, mode: str) -> str:
    if metadata.project:
        return metadata.project
    if metadata.topic:
        return metadata.topic
    if cwd:
        return Path(cwd).name
    lowered = message.lower()
    for marker in ("project ", "issue ", "repo ", "feature "):
        if marker in lowered:
            fragment = lowered.split(marker, 1)[1]
            return fragment.split()[0].strip(".,:;()[]")
    return "current work" if mode == "development" else "this"


def infer_status(message: str) -> str:
    lowered = message.lower()
    if any(word in lowered for word in ("error", "failed", "failure", "exception", "traceback", "unable", "cannot")):
        return "error"
    if any(phrase in lowered for phrase in ("need your input", "which do you prefer", "should i", "do you want", "choose between")):
        return "needs_input"
    if "?" in message and any(word in lowered for word in ("choose", "prefer", "want", "decide", "input")):
        return "needs_input"
    if any(word in lowered for word in ("completed", "done", "finished", "implemented", "fixed", "successful", "successfully")):
        return "completed"
    return "update"


def extract_detail(message: str) -> str:
    sentences = [part.strip() for part in SENTENCE_RE.split(message) if part.strip()]
    if not sentences:
        return "Work is in progress."
    return sentences[0].rstrip(".")


def normalize_for_speech(text: str) -> str:
    updated = text
    for raw, spoken in ACRONYM_REPLACEMENTS.items():
        updated = re.sub(rf"\b{re.escape(raw)}\b", spoken, updated)
    updated = re.sub(r"\b(\d)\b", r"\1", updated)
    return updated


def format_spoken_summary(status: str, subject: str, detail: str, mode: str, style: str, prefix: str) -> str:
    label = "project" if mode == "development" else "topic"
    subject_phrase = f"{label} {subject}" if subject not in {"this", "current work"} else subject
    normalized_detail = detail[:160].rstrip(".")

    if status == "completed":
        first = f"{prefix} I have completed {subject_phrase}."
    elif status == "error":
        first = f"{prefix} I have encountered an error with {subject_phrase}."
    elif status == "needs_input":
        first = f"{prefix} I need your input on {subject_phrase}."
    else:
        first = f"{prefix} I have an update on {subject_phrase}."

    if style == "terse":
        return normalize_for_speech(first)
    if style == "brief":
        return normalize_for_speech(f"{first} {normalized_detail}.")
    if style == "normal":
        second = normalized_detail if normalized_detail else "The latest work is ready for review"
        third = (
            "I am ready to continue when you are."
            if status == "needs_input"
            else "The next step is ready."
        )
        return normalize_for_speech(f"{first} {second}. {third}")
    return normalize_for_speech(f"{first} {normalized_detail}.")


def summarize_for_voice(message: str, cwd: str, default_mode: str, style: str, prefix: str) -> dict[str, str]:
    metadata = parse_metadata(message)
    cleaned = clean_message(message)
    mode = infer_mode(cleaned, metadata, cwd, default_mode)
    subject = infer_subject(cleaned, metadata, cwd, mode)
    status = infer_status(cleaned)
    detail = extract_detail(cleaned)
    spoken = format_spoken_summary(status, subject, detail, mode, style, prefix)
    return {
        "mode": mode,
        "subject": subject,
        "status": status,
        "detail": detail,
        "spoken": spoken,
    }
