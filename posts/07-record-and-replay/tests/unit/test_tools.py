"""The program's own tools, called directly."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from dep_doctor import tools
from dep_doctor.checks import CheckResult
from dep_doctor.contracts import Brief, Goal
from dep_doctor.job import Job
from dep_doctor.person import Person
from dep_doctor.workspace import Workspace
from tests.fakes import FakeChecks, FakePerson
from tests.harness import EXAMPLE

pytestmark = pytest.mark.anyio


@pytest.fixture
def job(tmp_path: Path) -> Job:
    brief = Brief(goals=(Goal(package="requests", version="2.34.2"),))
    return Job(brief, Workspace(EXAMPLE, tmp_path), needs_review=True, say=lambda line: None)


Call = Callable[..., Any]


def handlers(
    job: Job, monkeypatch: pytest.MonkeyPatch, checks: Any = None, person: Person | None = None
) -> dict[str, Call]:
    found: dict[str, Call] = {}

    def keep(name: str, version: str, tools: list[Any]) -> None:
        found.update({tool.name: tool.handler for tool in tools})

    monkeypatch.setattr(tools, "create_sdk_mcp_server", keep)
    reviewed = job.workspace.state()
    tools.make_server(job, checks or FakeChecks(), person or FakePerson(None), lambda: reviewed)
    return found


def touch(job: Job) -> None:
    path = job.workspace.root / "order_emails.py"
    path.write_text(path.read_text() + "\n")


async def test_a_verdict_on_older_files_does_not_count(
    job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    file_verdict = handlers(job, monkeypatch)["file_verdict"]
    touch(job)
    answer = await file_verdict({"approved": True, "objection": None})
    assert "doesn't count" in str(answer) and not job.reviews


async def test_a_result_for_files_that_moved_does_not_count(
    job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SlowChecks:
        async def run_tests(self, project_dir: Path) -> CheckResult:
            touch(job)
            return CheckResult(True, "3 passed")

    answer = await handlers(job, monkeypatch, SlowChecks())["run_tests"]({})
    assert "Run them again" in str(answer) and not job.tests


async def test_an_unclear_answer_stays_open_until_there_is_one(
    job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = FakePerson(None)
    ask = handlers(job, monkeypatch, person=person)["ask_owner"]
    await ask({"reason": "r"})
    assert job.is_decision_pending and job.brief.may_edit_code is None
    person.answer = False
    await ask({"reason": "r"})
    assert not job.is_decision_pending and job.brief.may_edit_code is False
