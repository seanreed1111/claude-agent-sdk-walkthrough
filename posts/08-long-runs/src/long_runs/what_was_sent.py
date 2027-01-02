"""Reading what the CLI sent to the model. The checks and the played model both go by this."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from long_runs.scripted_api import Request

# Claude Code's own words in its request for a summary (CLI 2.1.358).
_ASKS_FOR_SUMMARY = "create a detailed summary of the conversation"
_EXTRA_INSTRUCTIONS = "Additional Instructions:"
# What a resumed conversation says about a call that was cut off, in place of its result.
INTERRUPTED = "Tool call interrupted"


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict[str, Any]
    result: str
    failed: bool


def _blocks(request: Request) -> Iterator[dict[str, Any]]:
    for message in request["messages"]:
        content = message["content"]
        yield from [{"type": "text", "text": content}] if isinstance(content, str) else content


def _plain(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content or [])


def texts(request: Request) -> list[str]:
    """Every text in the request that isn't a tool's: system prompt, people, hooks, summaries."""
    system = request.get("system", "")
    found = [system] if isinstance(system, str) else [part["text"] for part in system]
    return found + [block["text"] for block in _blocks(request) if block["type"] == "text"]


def says(request: Request, sentence: str) -> bool:
    """Whether the model is told this, word for word, outside of tool results."""
    return any(sentence in text for text in texts(request))


def tool_calls(request: Request) -> list[ToolCall]:
    """The calls that are still in the conversation, with what came back."""
    results = {
        block["tool_use_id"]: block for block in _blocks(request) if block["type"] == "tool_result"
    }
    return [
        ToolCall(
            name=block["name"],
            input=block["input"],
            result=_plain(results[block["id"]].get("content")),
            failed=bool(results[block["id"]].get("is_error")),
        )
        for block in _blocks(request)
        if block["type"] == "tool_use" and block["id"] in results
    ]


def calls_since(request: Request, sentence: str) -> set[str] | None:
    """The tools that were called after a text said this, or None if no text did."""
    called: set[str] | None = None
    for block in _blocks(request):
        if block["type"] == "text" and sentence in block["text"]:
            called = set()
        elif block["type"] == "tool_use" and called is not None:
            called.add(block["name"])
    return called


def asks_for_summary(request: Request) -> bool:
    return any(_ASKS_FOR_SUMMARY in text for text in texts(request)[-2:])


def summary_instructions(request: Request) -> str:
    """What was added to Claude Code's own request for a summary."""
    return "\n".join(text.partition(_EXTRA_INSTRUCTIONS)[2] for text in texts(request)[-2:])
