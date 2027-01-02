"""A safe place to play a job: temp folders, a fake key, a played model, and the real CLI."""

from __future__ import annotations

import dataclasses
import shlex
import tempfile
from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import claude_agent_sdk
from claude_agent_sdk import ClaudeAgentOptions

from tools_that_work.agent import MakeServer, Report, agent_options, run_agent
from tools_that_work.config import Settings
from tools_that_work.jobs import EASY, MEMBER, Job, problem
from tools_that_work.played_model import PlayedModel
from tools_that_work.rooms import InMemoryRooms
from tools_that_work.scripted_api import Block, Request, ScriptedApi, ScriptedModel, call, say
from tools_that_work.what_was_sent import SERVER, ToolCall, our_tools, tool_calls

FAKE_KEY = "sk-ant-api03-FAKEFAKEFAKE"
MAX_TURNS = 100  # a run that has lost its place would go on for ever

BUNDLED_CLI = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SET_BY_THE_SDK = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_CODE_SDK_READS_SESSION_STATE",
)


class Lab(AbstractContextManager["Lab"]):
    """One empty Claude Code home, one empty working folder and one scripted model."""

    def __init__(self, model: ScriptedModel) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="tools-", ignore_cleanup_errors=True)
        root = Path(self._temp.name).resolve()
        self.cwd = root / "work"
        self.home = root / "home"
        self.cwd.mkdir()
        self.home.mkdir()
        self.api = ScriptedApi(model)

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
        }
        kept = [f'{name}="${name}"' for name in ("PATH", *SET_BY_THE_SDK)]
        given = [f"{name}={shlex.quote(value)}" for name, value in env.items()]
        command = " ".join(["exec env -i", *kept, *given, shlex.quote(str(BUNDLED_CLI)), '"$@"'])
        script = self.home / "sealed-claude"
        script.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
        script.chmod(0o700)
        return dataclasses.replace(
            options,
            env={},
            cli_path=script,
            cwd=self.cwd,
            max_turns=MAX_TURNS,
            max_budget_usd=None,  # the CLI puts a price on made-up tokens. Nothing is paid
        )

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


@dataclass(frozen=True)
class Played:
    """One job from start to end: what the agent says, and what the calendar says."""

    job: Job
    report: Report
    system: InMemoryRooms
    requests: Sequence[Request]

    @property
    def calls(self) -> list[ToolCall]:
        return tool_calls(self.requests[-1]) if self.requests else []

    @property
    def tools(self) -> dict[str, dict[str, Any]]:
        """Your tools as the model saw them."""
        return our_tools(self.requests[0]) if self.requests else {}

    @property
    def problems(self) -> dict[str, str]:
        """What is wrong in the calendar, by the title of the wish."""
        found = {wish.title: problem(wish, self.system) for wish in self.job.wishes}
        return {title: what for title, what in found.items() if what}


async def play(
    make_server: MakeServer,
    job: Job,
    *,
    writes_us_dates: bool = False,
    skips_looking: bool = False,
    adds_an_account: bool = False,
    system: InMemoryRooms | None = None,
) -> Played:
    """Play one job, offline. With ``system``, it goes on with a calendar from an earlier run."""
    system = system or job.system()
    model = PlayedModel(writes_us_dates, skips_looking, adds_an_account)
    with Lab(model) as lab:
        # The defaults, whatever your shell or .env holds.
        options = agent_options(make_server(system, MEMBER), MEMBER, Settings.model_construct())
        report = await run_agent(lab.seal(options), job.request)
        if lab.api.crashes:
            raise lab.api.crashes[0]
        return Played(job, report, system, tuple(lab.api.requests))


@dataclass
class _OneAfterTheOther:
    """A model that makes these calls, whatever comes back."""

    calls: Sequence[Block]
    made: int = 0

    def reply(self, request: Request) -> list[Block]:
        self.made += 1
        return [self.calls[self.made - 1] if self.made <= len(self.calls) else say("done")]


async def ask(
    make_server: MakeServer, *calls: tuple[str, dict[str, Any]], system: InMemoryRooms | None = None
) -> list[ToolCall]:
    """Call your tools directly, by way of the real CLI. Returns what a model would have read."""
    system = system or EASY.system()
    with Lab(_OneAfterTheOther([call(SERVER + name, **given) for name, given in calls])) as lab:
        options = agent_options(make_server(system, MEMBER), MEMBER, Settings.model_construct())
        await run_agent(lab.seal(options), "go")
        return tool_calls(lab.api.requests[-1])
