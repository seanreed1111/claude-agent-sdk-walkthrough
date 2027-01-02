"""Reading what the CLI sent to the model. The checks and the played model both go by this."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from skills_that_load.scripted_api import Request

# Claude Code's own words (CLI 2.1.358).
_LISTING = "The following skills are available for use with the Skill tool:"
_BODY = re.compile(r"Base directory for this skill: (\S+)\n+(.*)", re.DOTALL)
_AGAIN = "### Skill: "  # how each skill starts that Claude Code puts back after a summary
_FOR_SUMMARY = "Your task is to create a detailed summary"
_LISTED = re.compile(r"^- ([\w:-]+)(?: \([^)]*\))?: (.*)$", re.MULTILINE)


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict[str, Any]
    result: str
    failed: bool


@dataclass(frozen=True)
class OpenSkill:
    """A skill whose text is in the conversation."""

    folder: Path
    text: str


def _blocks(request: Request) -> Iterator[dict[str, Any]]:
    for message in request["messages"]:
        content = message["content"]
        yield from [{"type": "text", "text": content}] if isinstance(content, str) else content


def _plain(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content or [])


def texts(request: Request) -> list[str]:
    """Every text in the request that isn't a tool's: system prompt, people, lists, skills."""
    system = request.get("system", "")
    found = [system] if isinstance(system, str) else [part["text"] for part in system]
    return found + [block["text"] for block in _blocks(request) if block["type"] == "text"]


def tool_names(request: Request) -> set[str]:
    return {tool["name"] for tool in request.get("tools", [])}


def tool_calls(request: Request) -> list[ToolCall]:
    """The calls so far, with what came back."""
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


def asks_for_summary(request: Request) -> bool:
    return any(_FOR_SUMMARY in text for text in texts(request)[-2:])


def offered_skills(request: Request) -> dict[str, str]:
    """Name and description of each skill that the model is told about."""
    found: dict[str, str] = {}
    for text in texts(request):
        found.update(_LISTED.findall(text.partition(_LISTING)[2]))
    return found


def open_skills(request: Request) -> dict[str, OpenSkill]:
    """The skills whose text the model can read, by the name of their folder.

    After a summary they come back together in one text, and a long one without its end. One that
    is opened once more stands below that, and counts.
    """
    parts = [part for text in texts(request) for part in text.split(_AGAIN)]
    found = [_BODY.search(part) for part in parts]
    return {Path(match[1]).name: OpenSkill(Path(match[1]), match[2]) for match in found if match}
