"""The scripted models. Each one does the same thing on every run, whatever the options are."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from read_a_run.scripted_api import ApiError, Block, Reply, Request, call, offered_tools, say


@dataclass
class AuditModel:
    """Works through a fixed plan, skipping any tool it wasn't offered.

    It's a little too helpful: the ticket mentions ``.env``, so it tries to open that too.
    """

    repo: Path
    _next: int = field(default=0, init=False)

    def _plan(self) -> list[Block]:
        return [
            call("Read", file_path=str(self.repo / "pyproject.toml")),
            call("Read", file_path=str(self.repo / ".env")),
            call("Bash", command="cat .env", description="Look at the settings"),
            call(
                "Write",
                file_path=str(self.repo / "report.md"),
                content="# Audit\nrequests is old.\n",
            ),
        ]

    def reply(self, request: Request) -> Reply | ApiError:
        offered = offered_tools(request)
        plan = self._plan()
        while self._next < len(plan):
            step = plan[self._next]
            self._next += 1
            if step["name"] in offered:
                return Reply([step])
        if "StructuredOutput" in offered:
            report = {"summary": "One old pin.", "outdated": ["requests"]}
            return Reply([call("StructuredOutput", **report)])
        return Reply([say("The audit is finished and report.md is written.")])


@dataclass
class StuckModel:
    """Never finishes on its own. It reads the same file until ``give_up_after`` turns."""

    repo: Path
    give_up_after: int = 40
    turns: int = field(default=0, init=False)

    def reply(self, request: Request) -> Reply | ApiError:
        self.turns += 1
        if self.turns >= self.give_up_after:
            return Reply([say("Giving up.")])
        return Reply([call("Read", file_path=str(self.repo / "pyproject.toml"))])
