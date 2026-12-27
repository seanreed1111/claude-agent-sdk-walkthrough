"""Requests and answers as the Messages API has them: compare, match, and send again."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

Body = dict[str, Any]
BLANKED = "<REDACTED>"  # what the CLI writes in its request files instead of thinking text

# These differ between two runs that are otherwise the same, and say nothing about the job.
NOISE = (
    (re.compile(r"Today's date is \d{4}-\d{2}-\d{2}"), "Today's date is <date>"),
    (re.compile(r"(?m)^( - (?:OS Version|Platform|Shell): ).*$"), r"\1<machine>"),
    (re.compile(r"agentId: \w+"), "agentId: <id>"),
    (re.compile(r"duration_ms: \d+"), "duration_ms: <n>"),
)
SETTINGS = ("model", "max_tokens", "thinking", "output_config", "temperature", "tool_choice")


def swap_text(value: Any, old: str, new: str) -> Any:
    """Put one work folder in the place of another. Thinking is signed, so it stays as it is."""
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [swap_text(item, old, new) for item in value]
    if isinstance(value, dict):
        if value.get("type") in ("thinking", "redacted_thinking"):
            return value
        return {key: swap_text(item, old, new) for key, item in value.items()}
    return value


def _quiet(value: Any, folder: str) -> Any:
    if isinstance(value, str):
        value = value.replace(folder, "<work>")
        for pattern, replacement in NOISE:
            value = pattern.sub(replacement, value)
        return value
    if isinstance(value, list):
        items = [_quiet(item, folder) for item in value]
        if items and all(isinstance(i, dict) and i.get("type") == "tool_result" for i in items):
            # Calls made side by side report back in the order they finish.
            items.sort(key=lambda item: str(item["tool_use_id"]))
        return items
    if isinstance(value, dict):
        if value.get("type") == "thinking":
            return {"type": "thinking", "signature": value.get("signature")}
        return {k: _quiet(v, folder) for k, v in value.items() if k != "cache_control"}
    return value


def comparable(request: Body, folder: str) -> dict[str, Any]:
    """The parts of a request that are worth comparing, without the noise.

    ``notes`` are what the CLI itself adds to the conversation, such as a description of the
    machine. They change with its version, and the rest of the conversation doesn't.
    """
    said = request.get("messages") or []
    system = request.get("system") or []
    if isinstance(system, list):
        system = [b for b in system if "x-anthropic-billing-header" not in str(b.get("text"))]
    parts = {
        "settings": {key: request.get(key) for key in SETTINGS},
        "system": system,
        "tools": request.get("tools") or [],
        "notes": [m for m in said if m.get("role") == "system"],
        "messages": [m for m in said if m.get("role") != "system"],
    }
    return {name: _quiet(part, folder) for name, part in parts.items()}


def fingerprints(request: Body, folder: str) -> dict[str, str]:
    return {
        name: hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()[:16]
        for name, part in comparable(request, folder).items()
    }


def _essence(content: Any) -> tuple[str, ...]:
    """What identifies an answer inside a later request: its call ids, or else its text."""
    if isinstance(content, str):
        return (content,)
    ids = tuple(str(b["id"]) for b in content or [] if b.get("type") == "tool_use")
    return ids or tuple(str(b["text"]) for b in content or [] if b.get("type") == "text")


def first_message_of(request: Body, folder: str) -> str:
    messages = request.get("messages") or [{}]
    return json.dumps(_quiet(messages[0].get("content"), folder), sort_keys=True)


@dataclass
class _Conversation:
    first_message: str
    last_answer: tuple[str, ...] | None = None
    answers: int = 0


@dataclass
class Conversations:
    """Tells which conversation a request belongs to, from its content alone.

    Subagents work side by side, so the order of the requests says little, and an agent's id
    is random. But a request always repeats the answer that it continues from.
    """

    folder: str
    found: list[_Conversation] = field(default_factory=list)

    def place(self, request: Body) -> tuple[int, int]:
        """The conversation, and how many answers it has had so far."""
        first = first_message_of(request, self.folder)
        said = [m for m in request.get("messages") or [] if m.get("role") == "assistant"]
        if said:
            last = _essence(said[-1].get("content"))
            matches = [i for i, c in enumerate(self.found) if c.last_answer == last]
            matches.sort(key=lambda i: self.found[i].first_message != first)
            # No match: the history was rewritten, for example shortened to fit.
            matches += [i for i, c in enumerate(self.found) if c.first_message == first]
            if matches:
                return matches[0], self.found[matches[0]].answers
        self.found.append(_Conversation(first))
        return len(self.found) - 1, 0

    def answered(self, conversation: int, response: Body) -> None:
        known = self.found[conversation]
        known.last_answer = _essence(response.get("content"))
        known.answers += 1


def sse(response: Body) -> Iterator[str]:
    """A stored answer as the stream of events that the CLI expects."""

    def event(data: dict[str, Any]) -> str:
        return f"event: {data['type']}\ndata: {json.dumps(data)}\n\n"

    usage = response.get("usage") or {}
    start: Body = {**response, "content": [], "stop_reason": None, "stop_sequence": None}
    yield event({"type": "message_start", "message": start})
    for index, block in enumerate(response.get("content") or []):
        opening, deltas = _pieces(block)
        yield event({"type": "content_block_start", "index": index, "content_block": opening})
        for delta in deltas:
            yield event({"type": "content_block_delta", "index": index, "delta": delta})
        yield event({"type": "content_block_stop", "index": index})
    end = {key: response.get(key) for key in ("stop_reason", "stop_sequence")}
    yield event({"type": "message_delta", "delta": end, "usage": usage})
    yield event({"type": "message_stop"})


def _pieces(block: Body) -> tuple[Body, list[Body]]:
    match block.get("type"):
        case "text":
            return {**block, "text": ""}, [{"type": "text_delta", "text": block["text"]}]
        case "tool_use" | "server_tool_use" | "mcp_tool_use":
            text = json.dumps(block["input"])
            return {**block, "input": {}}, [{"type": "input_json_delta", "partial_json": text}]
        case "thinking":
            return {**block, "thinking": "", "signature": ""}, [
                {"type": "thinking_delta", "thinking": block["thinking"]},
                {"type": "signature_delta", "signature": block.get("signature", "")},
            ]
    return block, []  # anything else arrives whole
