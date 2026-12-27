"""One line per problem, written so that it can be acted on without opening anything else.

It says what went wrong (a code that never changes), whether trying again could help, what to
do, and how to see it happen again. Everything else about the run is found by its id.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from runlog.events import Finding


class Problem(BaseModel):
    """What is known about a code before it ever happens."""

    model_config = ConfigDict(frozen=True)

    category: Literal["agent", "api", "limit", "program"]
    hint: str
    is_retryable: bool = False  # could the same run, started again unchanged, just work?


class ErrorLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    at: datetime
    level: Literal["error"] = "error"
    code: str
    category: str
    message: str
    hint: str
    is_retryable: bool
    run_id: str  # also the trace id
    session_id: str | None
    agent: str | None
    steps: tuple[int, ...]
    show: str
    replay: str


class ErrorLog(Protocol):
    def write(self, line: ErrorLine) -> None: ...


class JsonErrorLog:
    """``ErrorLog`` as JSON lines in a file, which any log collector can read."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, line: ErrorLine) -> None:
        with self._path.open("a", encoding="utf-8") as file:
            file.write(line.model_dump_json() + "\n")


GENERIC_PROBLEMS: Mapping[str, Problem] = {
    "REPEATED_CALL": Problem(
        category="agent", hint="Refuse a call that was made twice on the same files."
    ),
    "WORK_AFTER_DONE": Problem(
        category="agent", hint="Close the tools once nothing is open any more."
    ),
    "NO_REPORT": Problem(
        category="agent", hint="Treat a run without a report as failed. Send the agent back first."
    ),
    "NO_VALID_REPORT": Problem(
        category="agent", hint="Read the refused reports: the schema or a check may be too strict."
    ),
    "TURN_LIMIT": Problem(
        category="limit", hint="Look for a loop before you raise the limit on turns."
    ),
    "BUDGET_SPENT": Problem(category="limit", hint="Look for a loop before you raise the budget."),
    "API_BUSY": Problem(
        category="api", hint="Nothing is wrong here. Try again later.", is_retryable=True
    ),
    "API_REFUSED": Problem(
        category="api", hint="Check the key, the model's name and the size of the request."
    ),
    "RUN_CUT_OFF": Problem(
        category="program",
        hint="The program was killed. Look for a time limit or a lack of memory, then start again.",
        is_retryable=True,
    ),
    "RUN_CRASHED": Problem(
        category="program", hint="The CLI ended without a result. Read the last steps."
    ),
}
UNKNOWN = Problem(category="program", hint="Add this code to the table of problems.")


def error_line(
    finding: Finding,
    problems: Mapping[str, Problem],
    run_id: str,
    session_id: str | None,
    program: str,
) -> ErrorLine:
    problem = problems.get(finding.code, UNKNOWN)
    return ErrorLine(
        at=finding.at,
        code=finding.code,
        category=problem.category,
        message=finding.message,
        hint=problem.hint,
        is_retryable=problem.is_retryable,
        run_id=run_id,
        session_id=session_id,
        agent=finding.agent,
        steps=finding.evidence,
        show=f"{program} runs show {run_id[:8]}",
        replay=f"{program} runs replay {run_id[:8]}",
    )
