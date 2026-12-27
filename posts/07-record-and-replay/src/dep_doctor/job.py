"""The state of one job: what was asked, what is known, and what is still open.

This is the heart of the package. A model has to remember all of this and report it
truthfully. The program simply has it, so every guard asks here and never the conversation.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from dep_doctor.brief import PINS, change_problem, unmet_goals
from dep_doctor.contracts import Blocked, Brief, Finished, Report, Verdict
from dep_doctor.workspace import Workspace


class FactSink(Protocol):
    """Takes what the program knows, for the record of the run."""

    def __call__(self, name: str, /, **data: Any) -> None: ...


def no_record(name: str, /, **data: Any) -> None:
    """The run isn't being recorded."""


@dataclass
class Job:
    brief: Brief
    workspace: Workspace
    needs_review: bool
    say: Callable[[str], None]
    # What is known about each version of the files. The key is ``Workspace.state()``, so an
    # edit makes a test run or a review out of date without anybody having to remember that.
    tests: dict[str, bool] = field(default_factory=dict)
    reviews: dict[str, Verdict] = field(default_factory=dict)
    is_decision_pending: bool = False
    is_decision_assumed: bool = False  # nobody said yes, and the ask guard is off
    reviews_opened: int = 0
    fact: FactSink = no_record

    def version(self) -> str:
        return self.workspace.state()

    def files(self) -> dict[str, bytes]:
        return self.workspace.files()

    def unmet(self) -> list[str]:
        return unmet_goals(self.brief, _text(self.workspace.files().get(PINS, b"")))

    def open_items(self) -> list[str]:
        """What is left to do. An empty list is the only definition of done.

        The items are the program's own words. The Stop hook sends them to the model as an
        instruction, so they never quote the project, the reviewer or the agent.
        """
        return self.before_review() or self.review_items()

    def before_review(self) -> list[str]:
        items = [
            "a file was changed in a way the brief doesn't cover"
            for name, (before, after) in self.workspace.changed().items()
            if change_problem(self.brief, name, _text(before), _text(after))
        ]
        items += self.unmet()
        passed = self.tests.get(self.workspace.state())
        if passed is None:
            items.append("the tests haven't run on this version of the files")
        elif not passed:
            items.append("the tests fail on this version of the files")
        return items

    def review_items(self) -> list[str]:
        if not self.needs_review:
            return []
        verdict = self.reviews.get(self.workspace.state())
        if verdict is None:
            return ["the reviewer hasn't approved this version of the files"]
        return [] if verdict.approved else ["the reviewer objected to this version of the files"]


def report_problem(job: Job, report: Report) -> str | None:
    """Why the record doesn't support this report, or ``None``."""
    match report.outcome:
        case Finished():
            items = job.open_items()
            return "Not finished yet:\n- " + "\n- ".join(items) if items else None
        case Blocked(because="decision_needed") if not job.is_decision_pending:
            return "No question is waiting for an answer. Ask with the ask_owner tool first."
        case Blocked(because="tests_fail") if job.tests.get(job.workspace.state()) is not False:
            return "There is no failing test run for this version of the files."
        case Blocked(because="review_rejected") if all(v.approved for v in job.reviews.values()):
            return "The reviewer hasn't objected to anything."
    return None


def _text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")
