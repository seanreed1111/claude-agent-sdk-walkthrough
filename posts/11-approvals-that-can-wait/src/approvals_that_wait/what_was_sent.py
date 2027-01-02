"""Reading what the CLI sent to the model. The checks and the played model both go by this."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from approvals_that_wait.scripted_api import Request

PAY = "mcp__bank__pay_invoice"
GOES_ON = "Continue from where you left off."  # what Claude Code adds when there's no prompt


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]
    result: str
    failed: bool


def _blocks(request: Request) -> Iterator[dict[str, Any]]:
    for message in request["messages"]:
        content = message["content"]
        for block in [{"type": "text", "text": content}] if isinstance(content, str) else content:
            yield {**block, "role": message["role"]}


def _plain(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content or [])


def prompts(request: Request) -> list[str]:
    """Every text that came in the name of the person."""
    return [
        block["text"]
        for block in _blocks(request)
        if block["type"] == "text" and block["role"] == "user"
    ]


def tool_calls(request: Request) -> list[ToolCall]:
    """The calls so far, with what came back."""
    results = {
        block["tool_use_id"]: block for block in _blocks(request) if block["type"] == "tool_result"
    }
    return [
        ToolCall(
            id=block["id"],
            name=block["name"],
            input=block["input"],
            result=_plain(results[block["id"]].get("content")),
            failed=bool(results[block["id"]].get("is_error")),
        )
        for block in _blocks(request)
        if block["type"] == "tool_use" and block["id"] in results
    ]
