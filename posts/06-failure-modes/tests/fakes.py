"""Fakes for offline tests: settings, a test suite that is judged by reading, and a person."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from dep_doctor.checks import CheckResult
from dep_doctor.config import Settings
from tests.scripted_api import Block

FAKE_KEY = SecretStr("sk-ant-api03-FAKEFAKEFAKE")
IMPORT_ERROR = "ImportError: cannot import name 'contextfilter' from 'jinja2'"


def make_settings(**overrides: Any) -> Settings:
    """Settings built from keyword arguments only: no env vars, no .env file."""
    return Settings(_env_file=None, **overrides)


class FakeChecks:
    """``ProjectChecks`` for order-emails, without installing anything.

    It knows the one fact that matters: jinja2 3.1 no longer has ``contextfilter``. The test
    marked ``network`` runs the same upgrade with the real packages.
    """

    def __init__(self) -> None:
        self.runs = 0

    async def run_tests(self, project_dir: Path) -> CheckResult:
        self.runs += 1
        pins = (project_dir / "pyproject.toml").read_text()
        code = (project_dir / "order_emails.py").read_text()
        if "jinja2==3.1.6" in pins and "contextfilter" in code:
            return CheckResult(False, IMPORT_ERROR)
        return CheckResult(True, "3 passed")


class FakePerson:
    """Gives one answer, and remembers what was asked."""

    def __init__(self, answer: bool | None) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    async def decide(self, question: str, reason: str) -> bool | None:
        self.asked.append((question, reason))
        return self.answer


def _text(node: Any) -> str:
    if isinstance(node, str):
        return node
    return "\n".join(block.get("text", "") for block in node or [])


class ScriptedModels:
    """Plays the agent and the reviewer. Each has a list of turns, and the last one repeats."""

    def __init__(self, agent: list[list[Block]], reviewer: list[list[Block]] | None = None) -> None:
        self._turns = {"agent": agent, "reviewer": reviewer or []}
        self.requests: dict[str, list[dict[str, Any]]] = {"agent": [], "reviewer": []}

    def __call__(self, body: dict[str, Any]) -> list[Block]:
        role = "reviewer" if "You review a change" in _text(body.get("system")) else "agent"
        done, turns = self.requests[role], self._turns[role]
        done.append(body)
        return turns[min(len(done), len(turns)) - 1]

    def seen(self, role: str) -> str:
        """Everything the last request of this role held, as one string."""
        return json.dumps(self.requests[role][-1]["messages"])
