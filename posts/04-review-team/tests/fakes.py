"""Fakes for offline tests: settings, sources, and a scripted model that knows who is asking."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, ClassVar

from pydantic import SecretStr

from dep_doctor.config import Settings
from dep_doctor.sources import SourceError, SourceNotFound
from tests.scripted_api import Block, say

FAKE_KEY = SecretStr("sk-ant-api03-FAKEFAKEFAKE")
LATEST = {"requests": "2.34.2", "urllib3": "2.8.1", "jinja2": "3.1.6"}
JINJA_CHANGES = "Version 3.1.0\n-------------\n- contextfilter is replaced by pass_context."


def make_settings(**overrides: Any) -> Settings:
    """Settings built from keyword arguments only: no env vars, no .env file."""
    return Settings(_env_file=None, **overrides)


class FakeSources:
    """``Sources`` with canned answers. ``broken`` maps a package to the error it raises."""

    def __init__(self, broken: dict[str, SourceError] | None = None) -> None:
        self.broken = broken or {}
        self.asked: list[tuple[str, str]] = []

    async def latest_version(self, name: str) -> str:
        if name not in LATEST:
            raise SourceNotFound(name)
        return LATEST[name]

    async def advisories(self, name: str, version: str) -> list[dict[str, Any]]:
        self.asked.append(("advisories", name))
        return [{"id": "CVE-2024-22195", "aliases": [], "fixed_in": ["3.1.3"], "details": "xss"}]

    async def changes_between(self, name: str, pinned: str, target: str) -> str:
        self.asked.append(("changelog", name))
        if name in self.broken:
            raise self.broken[name]
        return JINJA_CHANGES


Turn = list[Block]
Actor = Callable[[dict[str, Any]], Turn]


def _text(node: Any) -> str:
    if isinstance(node, str):
        return node
    return "\n".join(block.get("text", "") for block in node or [])


class Cast:
    """A model that plays every role. Each one gets its own script.

    ``supervisor`` is a list of turns. A specialist's script is a function of its task and of
    how many times it has been called for that task, because specialists run side by side.
    """

    MARKS: ClassVar = {
        "You lead a team": "supervisor",
        "Ask the changes agent": "supervisor",
        "You are a security analyst": "security",
        "You read changelogs": "changes",
        "You read Python code": "usage",
    }

    def __init__(
        self,
        supervisor: list[Turn] | None = None,
        **specialists: Callable[[dict[str, Any], int], Turn],
    ) -> None:
        self.supervisor = list(supervisor or [])
        self.specialists = specialists
        self.requests: dict[str, list[dict[str, Any]]] = {}

    def __call__(self, body: dict[str, Any]) -> Turn:
        system = _text(body.get("system"))
        role = next(role for mark, role in self.MARKS.items() if mark in system)
        self.requests.setdefault(role, []).append(body)
        if role == "supervisor":
            return self.supervisor.pop(0) if self.supervisor else [say("nothing left to say")]
        prompt = json.loads(_first_prompt(body))
        turn = sum(message["role"] == "assistant" for message in body["messages"])
        return self.specialists[role](prompt, turn)


def _first_prompt(body: dict[str, Any]) -> str:
    text = _text(body["messages"][0]["content"])
    return text[text.index("{") : text.rindex("}") + 1]


def tool_results(body: dict[str, Any]) -> list[str]:
    """The text of every tool result in one request, oldest first."""
    return [
        _text(block["content"])
        for message in body["messages"]
        if isinstance(message["content"], list)
        for block in message["content"]
        if block.get("type") == "tool_result"
    ]
