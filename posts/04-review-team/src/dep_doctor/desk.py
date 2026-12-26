"""The program's own record of who was asked what, and what came of it.

Both supervisors, the agent and the Python one, work through a ``Desk``. It is what the final
answer is checked against, and it survives when a run ends early.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from packaging.utils import canonicalize_name

from dep_doctor.contracts import (
    Assignment,
    ChangesReport,
    ChangesTask,
    Done,
    Failed,
    Filing,
    Lost,
    Role,
    SecurityTask,
    Task,
    Upgrade,
    UsageTask,
)
from dep_doctor.evidence import Lookups, NotAccepted, read_filing


class Refused(Exception):
    """This assignment makes no sense now. The message is written for the supervisor."""


@dataclass
class Case:
    role: Role
    task: Task
    outcome: Done | Failed | Lost | None = None
    rejected: int = 0
    last_problem: str = ""


class Desk:
    max_attempts = 2

    def __init__(
        self,
        project_dir: Path,
        upgrades: Sequence[Upgrade],
        log: Callable[[str], None] = lambda line: None,
    ) -> None:
        self.project_dir = project_dir
        self.upgrades = {canonicalize_name(u.package): u for u in upgrades}
        self.cases: dict[str, Case] = {}
        self.closed: set[Role] = set()  # roles the supervisor can't call any more
        self._log = log

    def latest(self, role: Role, package: str) -> Done | Failed | Lost | None:
        """The newest outcome for this role and package."""
        cases = self._cases_for(role, canonicalize_name(package))
        return cases[-1].outcome if cases else None

    def attempts(self, role: Role, package: str) -> int:
        return len(self._cases_for(role, canonicalize_name(package)))

    def assign(self, task_id: str, role: Role, assignment: Assignment) -> Task:
        """Open a case for a complete task, or raise ``Refused``."""
        task = self.complete(role, assignment)
        self.cases[task_id] = Case(role, task)
        self._log(f"{role}({canonicalize_name(task.package)}): asked")
        return task

    def complete(self, role: Role, assignment: Assignment) -> Task:
        """The supervisor's few words, plus everything the program knows already."""
        package = canonicalize_name(assignment.package)
        upgrade = self.upgrades.get(package)
        if upgrade is None:
            raise Refused(f"{package} is not under review. Choose from: {', '.join(self.upgrades)}")
        self._refuse_pointless_repeats(role, package, assignment)
        return self._task(role, upgrade, assignment.focus)

    def _cases_for(self, role: Role, package: str) -> list[Case]:
        return [
            case
            for case in self.cases.values()
            if case.role == role and canonicalize_name(case.task.package) == package
        ]

    def _refuse_pointless_repeats(self, role: Role, package: str, new: Assignment) -> None:
        earlier = self._cases_for(role, package)
        if not earlier:
            return
        last = earlier[-1]
        match last.outcome:
            case None:
                raise Refused(f"the {role} specialist is already working on {package}")
            case Done():
                raise Refused(f"you already have the {role} report on {package}")
            case Failed() | Lost() as failure:
                if failure.next_step == "give_up":
                    raise Refused(f"{failure.kind}: asking again would fail the same way")
                if len(earlier) >= self.max_attempts:
                    raise Refused(f"already tried {len(earlier)} times")
                if failure.next_step == "reword" and new.focus == last.task.focus:
                    raise Refused("the task was unclear: say what you need in 'focus'")

    def _task(self, role: Role, upgrade: Upgrade, focus: str | None) -> Task:
        match role:
            case "security":
                return SecurityTask(**upgrade.model_dump(), focus=focus)
            case "changes":
                return ChangesTask(**upgrade.model_dump(), focus=focus)
            case "usage":
                changes = self.latest("changes", upgrade.package)
                if not isinstance(changes, ChangesReport):
                    raise Refused("ask the changes specialist first: usage looks for its findings")
                if not changes.breaking:
                    raise Refused("the changes report lists nothing that could break")
                return UsageTask(package=upgrade.package, breaking=changes.breaking, focus=focus)

    def read(
        self, task_id: str, envelope: type[Filing[Any]], raw: dict[str, Any], lookups: Lookups
    ) -> Done | Failed:
        """Check what a specialist wants to hand in, without filing it yet."""
        case = self.cases[task_id]
        try:
            return read_filing(envelope, raw, case.task, lookups, self.project_dir)
        except NotAccepted as exc:
            case.rejected += 1
            case.last_problem = str(exc)
            self._log(f"{case.role}({case.task.package}): sent back: {str(exc).splitlines()[0]}")
            raise

    def invalid_report(self, task_id: str) -> Lost:
        """The failure to file when a specialist has used up its tries."""
        case = self.cases[task_id]
        detail = f"Not valid after {case.rejected} tries. Last problem: {case.last_problem}"
        return Lost(kind="invalid_report", detail=detail[:300])

    def close(self) -> None:
        """The run is over: whoever is still working will never report."""
        for task_id, case in self.cases.items():
            if case.outcome is None:
                detail = "The review ended while it was working."
                self.file(task_id, Lost(kind="cut_off", detail=detail))

    def file(self, task_id: str, outcome: Done | Failed | Lost) -> None:
        case = self.cases[task_id]
        case.outcome = outcome
        label = outcome.status if isinstance(outcome, Done) else f"{outcome.status}, {outcome.kind}"
        self._log(f"{case.role}({case.task.package}): {label}")
