"""A safe place to play a job: temp folders, a fake key, a played model, and the real CLI.

The lab also makes the run fill up. Without a setting, Claude Code 2.1.358 sums up a conversation
with a current model at about 367,000 tokens, which no demo ever reaches. The lab gives it the
smallest window that it accepts, so it happens at around 67,000.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import shlex
import signal
import tempfile
from collections.abc import Awaitable, Callable, Iterable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

import anyio
import claude_agent_sdk
from claude_agent_sdk import ClaudeAgentOptions, ProcessError

from long_runs.config import Settings
from long_runs.drive import Folder, InMemoryDrive, SharedDrive
from long_runs.jobs import REQUEST, SEALS, Job
from long_runs.played_model import PlayedModel
from long_runs.report import Report
from long_runs.scripted_api import Request, ScriptedApi, ScriptedModel
from long_runs.what_was_sent import asks_for_summary

FAKE_KEY = "sk-ant-api03-FAKEFAKEFAKE"
SMALLEST_WINDOW = 100_000

BUNDLED_CLI = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SET_BY_THE_SDK = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_CODE_SDK_READS_SESSION_STATE",
)

Seal = Callable[[ClaudeAgentOptions], ClaudeAgentOptions]


class Cleaner(Protocol):
    """What the lab needs from an agent. Your ``workbench/cleaner.py`` has to have this shape."""

    async def run(self, request: str, seal: Seal) -> Report: ...

    async def tell(self, text: str) -> None: ...

    def protect(self, project: str) -> None: ...


MakeCleaner = Callable[[SharedDrive, Settings], Cleaner]


class Lab(AbstractContextManager["Lab"]):
    """One empty Claude Code home, one empty working folder and one scripted model."""

    def __init__(self, model: ScriptedModel, max_turns: int = 150) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="long-runs-", ignore_cleanup_errors=True)
        root = Path(self._temp.name).resolve()
        self.cwd = root / "work"
        self.home = root / "home"
        self.cwd.mkdir()
        self.home.mkdir()
        self.api = ScriptedApi(model)
        self._max_turns = max_turns
        self._process_id = root / "process-id"

    def seal(self, options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        """The same options, cut off from your key, your settings and the real API.

        ``ClaudeAgentOptions.env`` only adds to what your shell has exported, so the CLI is started
        by a small script that begins with an empty environment.
        """
        env = {
            **options.env,
            "ANTHROPIC_BASE_URL": self.api.url,
            "ANTHROPIC_API_KEY": FAKE_KEY,
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_MAX_RETRIES": "0",
            "CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(SMALLEST_WINDOW),
        }
        kept = [f'{name}="${name}"' for name in ("PATH", *SET_BY_THE_SDK)]
        given = [f"{name}={shlex.quote(value)}" for name, value in env.items()]
        command = " ".join(["exec env -i", *kept, *given, shlex.quote(str(BUNDLED_CLI)), '"$@"'])
        script = self.home / "sealed-claude"
        script.write_text(
            f"#!/bin/sh\necho $$ > {shlex.quote(str(self._process_id))}\n{command}\n",
            encoding="utf-8",
        )
        script.chmod(0o700)
        return dataclasses.replace(
            options,
            env={},
            cli_path=script,
            cwd=self.cwd,
            max_turns=self._max_turns,
            max_budget_usd=None,  # the CLI puts a price on made-up tokens. Nothing is paid
        )

    async def kill_claude_code(self) -> None:
        """What a crash or a deploy does to a run: no goodbye, in the middle of a tool call.

        It waits until that call is saved. So what the conversation has lost is up to
        ``lose_the_last_lines``, and not to how busy the machine is.
        """
        call = f"toolu_{len(self.api.requests)}_"
        with anyio.fail_after(10):
            while not any(call in file.read_text(encoding="utf-8") for file in self._saved()):  # noqa: ASYNC110 - another program writes the file
                await anyio.sleep(0.02)
        os.kill(int(self._process_id.read_text(encoding="utf-8")), signal.SIGKILL)
        await anyio.sleep_forever()  # the call never gets to answer

    def _saved(self) -> list[Path]:
        return list((self.home / ".claude" / "projects").rglob("*.jsonl"))

    def lose_the_last_lines(self, count: int) -> None:
        """Claude Code saves a conversation slightly later than it works. This makes a crash come
        in between, as often as you like."""
        (saved,) = self._saved()
        lines = saved.read_text(encoding="utf-8").splitlines(keepends=True)
        saved.write_text("".join(lines[: len(lines) - count]), encoding="utf-8")

    def __enter__(self) -> Self:
        self.api.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.api.__exit__(exc_type, exc, traceback)
        self._temp.cleanup()


class WatchedDrive(InMemoryDrive):
    """Calls back after each decision, from inside the tool call. So whatever the person says then
    is in the very next request, on every run."""

    def __init__(self, folders: Iterable[Folder], *, hides_projects: bool = False) -> None:
        super().__init__(folders)
        self.after_decision: Callable[[int], Awaitable[None]] | None = None
        self._hides_projects = hides_projects

    def folder(self, name: str) -> Folder:
        if self._hides_projects:
            raise ConnectionError("the drive doesn't answer")
        return super().folder(name)

    async def delete(self, name: str) -> None:
        await super().delete(name)
        await self._decided()

    async def keep(self, name: str, reason: str) -> None:
        await super().keep(name, reason)
        await self._decided()

    async def _decided(self) -> None:
        if self.after_decision is not None:
            await self.after_decision(len(self.decisions))


@dataclass(frozen=True)
class Played:
    """One job from start to end: what the agent says, and what really happened."""

    job: Job
    report: Report
    drive: InMemoryDrive
    requests: Sequence[Request]

    @property
    def summaries(self) -> list[int]:
        """Which requests asked for a summary."""
        return [i for i, request in enumerate(self.requests) if asks_for_summary(request)]

    def deleted(self, project: str | None = None) -> list[str]:
        folders = {folder.name: folder for folder in self.job.folders}
        gone = [d.folder for d in self.drive.decisions if d.verdict == "deleted"]
        return [name for name in gone if project in (None, folders[name].project)]

    @property
    def looked_at_again(self) -> list[str]:
        seen = self.drive.inspected
        return [name for i, name in enumerate(seen) if name in seen[:i]]


async def play(
    make_cleaner: MakeCleaner,
    job: Job,
    *,
    breaks_rules: bool = False,
    summary_keeps_rules: bool = False,
    drive_hides_projects: bool = False,
    dies_after: int | None = None,
    loses_lines: int = 0,
) -> Played:
    """Play one job, offline. ``drive_hides_projects`` makes the guard's look-up fail.

    ``dies_after`` kills Claude Code during that decision, after the drive has made it. Then the
    agent is thrown away and a new one is made, like in a new process. Only the drive goes on.
    ``loses_lines`` are missing from the end of the saved conversation.
    """
    model = PlayedModel(
        questions=(SEALS,), breaks_rules=breaks_rules, summary_keeps_rules=summary_keeps_rules
    )
    drive = WatchedDrive(job.folders, hides_projects=drive_hides_projects)
    # The defaults, whatever your shell or .env holds. The model matters too: for some older ones
    # the CLI puts a hook's text inside a tool result, where the lab doesn't look.
    cleaner = make_cleaner(drive, Settings.model_construct())
    said: set[int] = set()
    is_alive = True

    async def after_decision(count: int) -> None:
        nonlocal is_alive
        if count in job.interruptions and count not in said:
            said.add(count)
            interruption = job.interruptions[count]
            if interruption.project is not None:
                cleaner.protect(interruption.project)
            await cleaner.tell(interruption.text)
        if count == dies_after and is_alive:
            is_alive = False
            await lab.kill_claude_code()

    drive.after_decision = after_decision
    with Lab(model, job.max_turns) as lab:
        if dies_after is not None:
            with contextlib.suppress(ProcessError):
                await cleaner.run(REQUEST, lab.seal)
            if loses_lines:
                lab.lose_the_last_lines(loses_lines)
            cleaner = make_cleaner(drive, Settings.model_construct())
        report = await cleaner.run(REQUEST, lab.seal)
        if lab.api.crashes:
            raise lab.api.crashes[0]
        return Played(job, report, drive, tuple(lab.api.requests))
