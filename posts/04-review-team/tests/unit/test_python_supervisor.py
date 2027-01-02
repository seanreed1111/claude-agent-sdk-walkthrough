"""The Python supervisor with a fake team: no CLI, no model."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import anyio
import pytest
from claude_agent_sdk import ClaudeAgentOptions, CLIConnectionError, Message, ResultMessage

from dep_doctor.contracts import FILINGS, Assignment, Done, Failed, Lost
from dep_doctor.desk import Desk
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.team import ClaudeTeam, consult, review_in_python
from tests.fakes import FAKE_KEY, FakeSources, make_settings
from tests.scripts import CHANGES, SECURITY
from tests.unit.test_desk import JINJA, looked_up

pytestmark = pytest.mark.anyio


class FakeTeam:
    """A ``Team`` is anything with ``ask()``."""

    def __init__(self, *security: Done | Failed | Lost) -> None:
        self.security = list(security)
        self.asked: list[str] = []

    async def ask(self, desk: Desk, task_id: str) -> Done | Failed | Lost:
        role = desk.cases[task_id].role
        self.asked.append(role)
        if role == "security" and self.security:
            return self.security.pop(0)
        report = SECURITY if role == "security" else CHANGES | {"breaking": []}
        return desk.read(task_id, FILINGS[role], {"outcome": report}, looked_up(desk))


async def test_it_retries_once_and_only_when_that_can_help() -> None:
    down = Lost(kind="api_error", detail="x")
    gone = Lost(kind="turn_limit", detail="x")
    for first, times in ((down, 2), (gone, 1)):
        team = FakeTeam(first)
        review = await review_in_python(Desk(Path("."), [JINJA]), team)
        assert team.asked.count("security") == times
        assert review.decisions[0].severity == ("medium" if times == 2 else "unknown")
    team = FakeTeam(down, down, down)
    await review_in_python(Desk(Path("."), [JINJA]), team)
    assert team.asked.count("security") == 2


class BrokenRunner:
    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        raise CLIConnectionError("no process")
        yield  # makes this a generator


async def test_a_crash_becomes_a_lost_report() -> None:
    team = ClaudeTeam(make_settings(), StaticKeyProvider(FAKE_KEY), FakeSources(), BrokenRunner())
    desk = Desk(Path("."), [JINJA])
    task_id = await consult(desk, team, "security", Assignment(package="jinja2"))
    outcome = desk.cases[task_id].outcome
    assert isinstance(outcome, Lost) and outcome.kind == "crashed"


class CountingRunner:
    """Records how many runs are open at once, and the budget each one was given.

    The runs end two by two. So how much is spent when the next one starts doesn't depend on time.
    """

    def __init__(self) -> None:
        self.open = self.most = 0
        self.budgets: list[float | None] = []
        self._pair = anyio.Event()

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        self.budgets.append(options.max_budget_usd)
        self.open += 1
        self.most = max(self.most, self.open)
        pair = self._pair
        if self.open == 2:
            self._pair = anyio.Event()
            pair.set()
        with anyio.fail_after(10):
            await pair.wait()
        self.open -= 1
        yield ResultMessage(
            subtype="error_max_turns",
            duration_ms=1,
            duration_api_ms=1,
            is_error=True,
            num_turns=1,
            session_id="s",
            total_cost_usd=0.2,
        )


async def test_runs_share_the_slots_and_the_budget() -> None:
    runner = CountingRunner()
    settings = make_settings(max_parallel=2, max_budget_usd=0.7)
    team = ClaudeTeam(settings, StaticKeyProvider(FAKE_KEY), FakeSources(), runner)
    upgrades = [JINJA.model_copy(update={"package": name}) for name in ("a", "b", "c")]
    desk = Desk(Path("."), upgrades)
    await review_in_python(desk, team)
    assert runner.most == 2
    assert runner.budgets == pytest.approx([0.25, 0.25, 0.25, 0.25])
    kinds = [case.outcome.kind for case in desk.cases.values() if isinstance(case.outcome, Lost)]
    assert sorted(kinds) == ["budget"] * 2 + ["turn_limit"] * 4


async def test_nobody_starts_once_the_budget_is_gone() -> None:
    team = ClaudeTeam(make_settings(), StaticKeyProvider(FAKE_KEY), FakeSources(), BrokenRunner())
    team.spent_usd = 1.0
    desk = Desk(Path("."), [JINJA])
    task_id = await consult(desk, team, "security", Assignment(package="jinja2"))
    outcome = desk.cases[task_id].outcome
    assert isinstance(outcome, Lost) and outcome.kind == "budget"
