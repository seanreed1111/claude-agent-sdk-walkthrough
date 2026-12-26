"""What the program does with an agent supervisor's result, with a fake runner."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, CLIConnectionError, Message, ResultMessage

from dep_doctor.cli import run_agent
from dep_doctor.contracts import Assignment, ChangesReport, Lost
from dep_doctor.desk import Desk
from tests.scripts import CHANGES
from tests.unit.test_desk import JINJA

pytestmark = pytest.mark.anyio


class OneResult:
    def __init__(self, answer: Any) -> None:
        self._result = ResultMessage(
            subtype="success",
            duration_ms=1,
            duration_api_ms=1,
            is_error=False,
            num_turns=1,
            session_id="s",
            total_cost_usd=0.02,
            structured_output=answer,
        )

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        yield self._result


class Dies:
    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        raise CLIConnectionError("no process")
        yield  # makes this a generator


def make_desk() -> Desk:
    desk = Desk(Path("."), [JINJA])
    desk.assign("1", "changes", Assignment(package="jinja2"))
    desk.file("1", ChangesReport.model_validate(CHANGES | {"breaking": []}))
    desk.assign("2", "security", Assignment(package="jinja2"))  # still open
    return desk


def answer(severity: str) -> dict[str, Any]:
    decision = {"package": "jinja2", "action": "upgrade", "severity": severity, "because": "x"}
    return {"decisions": [decision]}


async def test_a_supervisor_that_dies_leaves_the_record() -> None:
    desk = make_desk()
    review, cost, problem = await run_agent(Dies(), ClaudeAgentOptions(), desk)
    assert (review, cost) == (None, None) and "ended unexpectedly" in problem
    lost = desk.latest("security", "jinja2")
    assert isinstance(lost, Lost) and lost.kind == "cut_off"


async def test_the_result_is_checked_again_outside_the_agent() -> None:
    """A hook is the agent's feedback. This check is the program's own."""

    async def ending(structured_output: Any) -> tuple[bool, str]:
        runner = OneResult(structured_output)
        review, cost, problem = await run_agent(runner, ClaudeAgentOptions(), make_desk())
        assert cost == 0.02
        return review is not None, problem

    assert await ending(answer("unknown")) == (True, "")
    accepted, problem = await ending(answer("none"))
    assert not accepted and "severity is 'unknown'" in problem
    assert await ending(None) == (False, "it ended in plain text")
