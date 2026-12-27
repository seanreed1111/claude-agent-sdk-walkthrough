"""The guards one call at a time, for what a whole run can't pin down."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from claude_agent_sdk import HookContext, HookInput

from dep_doctor.contracts import Brief, Goal
from dep_doctor.guards import ALL_GUARDS, REVIEWER, Guards
from dep_doctor.job import Job
from dep_doctor.tools import FILE_VERDICT, RUN_TESTS
from dep_doctor.workspace import Workspace
from tests.harness import EXAMPLE

pytestmark = pytest.mark.anyio
CONTEXT = cast(HookContext, {"signal": None})
APPROVE: dict[str, Any] = {"approved": True, "objection": None}


class Desk:
    def __init__(self, folder: Path) -> None:
        self.said: list[str] = []
        brief = Brief(goals=(Goal(package="requests", version="2.34.2"),))
        self.job = Job(brief, Workspace(EXAMPLE, folder), needs_review=True, say=self.said.append)
        self.guards = Guards(self.job, ALL_GUARDS, max_tries=3)

    def write(self, old: str, new: str, name: str = "pyproject.toml") -> None:
        path = self.job.workspace.root / name
        path.write_bytes(path.read_bytes().replace(old.encode(), new.encode()))

    async def ask(self, tool: str, by: str | None = None, **tool_input: Any) -> str:
        """The reason for a refusal, or an empty string when the call may go ahead."""
        data = self._data("PreToolUse", tool, tool_input, by)
        answer = await self.guards.before_tool(data, None, CONTEXT)
        output = cast(dict[str, Any], answer).get("hookSpecificOutput", {})
        return str(output.get("permissionDecisionReason", ""))

    async def did_read(self, name: str, by: str | None) -> None:
        data = self._data("PostToolUse", "Read", {"file_path": name}, by)
        await self.guards.after_read(data, None, CONTEXT)

    @staticmethod
    def _data(event: str, tool: str, tool_input: dict[str, Any], by: str | None) -> HookInput:
        data = {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input}
        return cast(HookInput, data | ({"agent_type": by} if by else {}))

    async def ready_for_review(self) -> None:
        self.write("requests==2.31.0", "requests==2.34.2")
        self.job.tests[self.job.workspace.state()] = True
        assert await self.ask("Agent") == ""


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


async def test_each_agent_has_only_its_own_tools(desk: Desk) -> None:
    assert "not one of your tools" in await desk.ask("Bash", command="ls")
    assert "not one of your tools" in await desk.ask(FILE_VERDICT, **APPROVE)
    for tool in ("Edit", "Agent", "StructuredOutput", RUN_TESTS):
        assert "not one of your tools" in await desk.ask(tool, REVIEWER)


async def test_only_the_reviewers_own_reading_counts(desk: Desk) -> None:
    await desk.ready_for_review()
    await desk.did_read("pyproject.toml", by=None)  # the agent that made the change
    assert "Read these files first" in await desk.ask(FILE_VERDICT, REVIEWER, **APPROVE)
    await desk.did_read("pyproject.toml", by=REVIEWER)
    assert await desk.ask(FILE_VERDICT, REVIEWER, **APPROVE) == ""


async def test_a_new_review_starts_from_nothing(desk: Desk) -> None:
    await desk.ready_for_review()
    await desk.did_read("pyproject.toml", by=REVIEWER)
    await desk.guards.after_failed_review(cast(HookInput, {}), None, CONTEXT)
    assert await desk.ask("Agent", prompt="again") == ""
    assert "Read these files first" in await desk.ask(FILE_VERDICT, REVIEWER, **APPROVE)


async def test_no_review_before_the_work_is_ready(desk: Desk) -> None:
    assert "Not ready for review" in await desk.ask("Agent")


async def test_reviews_without_a_verdict_run_out_too(desk: Desk) -> None:
    await desk.ready_for_review()
    for number in range(2):
        await desk.guards.after_failed_review(cast(HookInput, {}), None, CONTEXT)
        assert await desk.ask("Agent", prompt=str(number)) == ""
    await desk.guards.after_failed_review(cast(HookInput, {}), None, CONTEXT)
    assert "No more reviews" in await desk.ask("Agent", prompt="last")


async def test_a_refused_call_may_be_right_once_the_answer_is_there(desk: Desk) -> None:
    change = {
        "file_path": "order_emails.py",
        "old_string": "def money",
        "new_string": "def cash",
    }
    for _ in range(2):
        assert "nobody has decided" in await desk.ask("Edit", **change)
    assert "twice" in await desk.ask("Edit", **change)
    desk.job.brief = desk.job.brief.model_copy(update={"may_edit_code": True})
    assert await desk.ask("Edit", **change) == ""


async def test_an_edit_must_match_exactly_one_place(desk: Desk) -> None:
    edit = {"file_path": "pyproject.toml", "new_string": "x"}
    assert "exactly" in await desk.ask("Edit", old_string="not there", **edit)
    assert "exactly" in await desk.ask("Edit", old_string="", **edit)
    assert "more than once" in await desk.ask("Edit", old_string="==", **edit)


async def test_windows_line_endings_are_no_obstacle(desk: Desk) -> None:
    desk.write("\n", "\r\n")
    desk.job.workspace.start = desk.job.workspace.files()
    old = '"requests==2.31.0",\n    "urllib3'
    new = old.replace("2.31.0", "2.34.2")
    refusal = await desk.ask("Edit", file_path="pyproject.toml", old_string=old, new_string=new)
    assert refusal == ""
