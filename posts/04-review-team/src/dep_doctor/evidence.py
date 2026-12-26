"""What a schema can't check: whether a report is about the right thing, and is true.

A valid ``UsageReport`` can still name a line that doesn't exist. Where the program can look
for itself, it does, before anyone relies on the report.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version
from pydantic import ValidationError

from dep_doctor.contracts import (
    ChangesReport,
    ChangesTask,
    Done,
    Failed,
    Filing,
    SecurityReport,
    Task,
    Upgrade,
    UsageReport,
    UsageTask,
)
from dep_doctor.permissions import path_problem
from dep_doctor.specialists import SOURCE_TOOLS


class NotAccepted(Exception):
    """The message is written for the model that has to correct its answer."""


def explain(error: ValidationError) -> str:
    """Pydantic's own words, one problem per line, without echoing the input back."""
    problems = [
        f"{'.'.join(str(part) for part in item['loc']) or 'answer'}: {item['msg']}"
        for item in error.errors(include_url=False, include_input=False)[:5]
    ]
    return "\n".join(problems)


class Lookups:
    """What one specialist really looked up. A ``PostToolUse`` hook fills it.

    That hook only runs for calls that worked. So a specialist whose look-up failed can't
    report "nothing found": it has to report the failure.
    """

    def __init__(self, project_dir: Path) -> None:
        self._root = project_dir.resolve()
        self._files: set[Path] = set()
        self._upgrades: set[Upgrade] = set()

    def note(self, tool_name: str, tool_input: dict[str, Any]) -> None:
        if tool_name == "Read":
            self._files.add((self._root / tool_input["file_path"]).resolve())
        elif tool_name in SOURCE_TOOLS:
            self._upgrades.add(Upgrade.model_validate(tool_input))

    def has_file(self, name: str) -> bool:
        return (self._root / name).resolve() in self._files

    def has_upgrade(self, task: Upgrade) -> bool:
        return any(
            canonicalize_name(seen.package) == canonicalize_name(task.package)
            and (seen.pinned, seen.target) == (task.pinned, task.target)
            for seen in self._upgrades
        )


def read_filing(
    envelope: type[Filing[Any]],
    raw: dict[str, Any],
    task: Task,
    lookups: Lookups,
    project_dir: Path,
) -> Done | Failed:
    """The checked outcome inside a filing, or ``NotAccepted`` with the reason."""
    try:
        outcome: Done | Failed = envelope.model_validate(raw).outcome
    except ValidationError as exc:
        raise NotAccepted(explain(exc)) from exc
    if isinstance(outcome, Done):
        _check_facts(outcome, task, lookups, project_dir)
    return outcome


def _check_facts(report: Done, task: Task, lookups: Lookups, project_dir: Path) -> None:
    if canonicalize_name(report.package) != canonicalize_name(task.package):
        raise NotAccepted(f"your task is {task.package}, not {report.package}")
    if isinstance(task, Upgrade) and not lookups.has_upgrade(task):
        raise NotAccepted(
            f"you have no answer from your tool for {task.package} {task.pinned} to "
            f"{task.target}: look it up, or hand in a failure"
        )
    match report, task:
        case ChangesReport(), ChangesTask():
            for change in report.breaking:
                if not _between(task.pinned, change.in_version, task.target):
                    raise NotAccepted(
                        f"{change.name}: {change.in_version} is not a release after "
                        f"{task.pinned} and up to {task.target}"
                    )
        case UsageReport(), UsageTask():
            _check_usage(report, task, lookups, project_dir)
        case SecurityReport(), _:
            pass  # the ids are only checked for shape, see docs/architecture.md


def _between(low: str, version: str, high: str) -> bool:
    try:
        return Version(low) < Version(version) <= Version(high)
    except InvalidVersion:
        return False


def _lines(project_dir: Path, name: str) -> Sequence[str]:
    problem = path_problem(project_dir, name)
    if problem:
        raise NotAccepted(problem)
    try:
        return (project_dir / name).read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise NotAccepted(f"{name} can't be read as a file of this project") from exc


def _check_usage(report: UsageReport, task: UsageTask, lookups: Lookups, project_dir: Path) -> None:
    for name in report.files_read:
        _lines(project_dir, name)
        if not lookups.has_file(name):
            raise NotAccepted(f"you have not read {name}")
    known = {change.name for change in task.breaking}
    for use in report.uses:
        if use.change not in known:
            raise NotAccepted(f"{use.change!r} is not one of the breaking changes in your task")
        lines = _lines(project_dir, use.file)
        if use.line > len(lines) or lines[use.line - 1].strip() != use.code.strip():
            raise NotAccepted(f"{use.file} line {use.line} does not read {use.code!r}")
