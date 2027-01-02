"""Reading what the CLI sent to the model. The checks and the played model both go by this."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from tools_that_work.scripted_api import Request

SERVER = "mcp__rooms__"
# What Claude Code puts in place of a long result (CLI 2.1.358).
CUT = ("<persisted-output>", "exceeds maximum allowed tokens")


@dataclass(frozen=True)
class ToolCall:
    name: str  # without the server's name in front
    input: dict[str, Any]
    result: str
    failed: bool

    @property
    def was_cut(self) -> bool:
        return any(words in self.result for words in CUT)


def _blocks(request: Request) -> Iterator[dict[str, Any]]:
    for message in request["messages"]:
        content = message["content"]
        yield from [{"type": "text", "text": content}] if isinstance(content, str) else content


def _plain(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content or [])


def texts(request: Request) -> list[str]:
    """Every text in the request that isn't a tool's: the system prompt and the person."""
    system = request.get("system", "")
    found = [system] if isinstance(system, str) else [part["text"] for part in system]
    return found + [block["text"] for block in _blocks(request) if block["type"] == "text"]


def our_tools(request: Request) -> dict[str, dict[str, Any]]:
    """Our tools as the model sees them: name, description and the schema of the inputs."""
    return {
        tool["name"].removeprefix(SERVER): tool
        for tool in request.get("tools", [])
        if tool["name"].startswith(SERVER)
    }


def tool_calls(request: Request) -> list[ToolCall]:
    """The calls so far, with what came back."""
    results = {
        block["tool_use_id"]: block for block in _blocks(request) if block["type"] == "tool_result"
    }
    return [
        ToolCall(
            name=block["name"].removeprefix(SERVER),
            input=block["input"],
            result=_plain(results[block["id"]].get("content")),
            failed=bool(results[block["id"]].get("is_error")),
        )
        for block in _blocks(request)
        if block["type"] == "tool_use" and block["id"] in results
    ]
