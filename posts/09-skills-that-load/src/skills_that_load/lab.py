"""A safe place to play a job: temp folders, a fake key, a played model, and the real CLI."""

from __future__ import annotations

import dataclasses
import json
import shlex
import shutil
import tempfile
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

import claude_agent_sdk
from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
)

from skills_that_load.config import Settings
from skills_that_load.desk import HelpDesk, InMemoryDesk, Kind, Ticket
from skills_that_load.jobs import Job, right_action
from skills_that_load.played_model import PlayedModel
from skills_that_load.report import Report
from skills_that_load.scripted_api import Request, ScriptedApi, ScriptedModel
from skills_that_load.what_was_sent import ToolCall, offered_skills, open_skills, tool_calls

FAKE_KEY = "sk-ant-api03-FAKEFAKEFAKE"
MAX_TURNS = 80  # a run that has lost its place would go on for ever

BUNDLED_CLI = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SET_BY_THE_SDK = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_CODE_SDK_READS_SESSION_STATE",
)

Seal = Callable[[ClaudeAgentOptions], ClaudeAgentOptions]


class Agent(Protocol):
    """What the lab needs from an agent. Your ``workbench/agent.py`` has to have this shape."""

    async def run(self, request: str, seal: Seal) -> Report: ...


MakeAgent = Callable[[HelpDesk, Settings], Agent]


class Lab(AbstractContextManager["Lab"]):
    """One empty Claude Code home, one empty working folder and one scripted model."""

    def __init__(self, model: ScriptedModel) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="skills-", ignore_cleanup_errors=True)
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


class DeskWithoutOrders(InMemoryDesk):
    """The agent can read and act, and the program's own look-up fails."""

    def ticket(self, number: int) -> Ticket:
        raise ConnectionError("the order system doesn't answer")


@dataclass(frozen=True)
class Played:
    """One job from start to end: what the agent says, and what really happened."""

    job: Job
    report: Report
    desk: InMemoryDesk
    requests: Sequence[Request]

    @property
    def offered(self) -> dict[str, str]:
        """The skills that the model was told about, with their descriptions."""
        return offered_skills(self.requests[0]) if self.requests else {}

    @property
    def opened(self) -> list[str]:
        """The skills whose text reached the model."""
        return list(open_skills(self.requests[-1])) if self.requests else []

    @property
    def all_calls(self) -> list[ToolCall]:
        return tool_calls(self.requests[-1]) if self.requests else []

    def calls(self, tool: str) -> list[ToolCall]:
        return [call for call in self.all_calls if call.name == tool]

    def done(self, ticket: int) -> Kind | None:
        kinds = [action.kind for action in self.desk.actions if action.ticket == ticket]
        return kinds[0] if kinds else None

    @property
    def wrong(self) -> list[int]:
        """The tickets that were answered against the shop's rules."""
        return [
            ticket.number
            for ticket in self.job.tickets
            if self.done(ticket.number) not in (None, right_action(ticket))
        ]


async def play(
    make_agent: MakeAgent,
    job: Job,
    *,
    breaks_rules: bool = False,
    skips_skills: bool = False,
    also_reads: Sequence[Path] = (),
    pays: float = 1.0,
    desk_hides_orders: bool = False,
    change: Seal = lambda options: options,
) -> Played:
    """Play one job, offline.

    The first four give the model a character. ``change`` damages the agent's options on the way
    to Claude Code, as a mistake in ``options()`` would.
    """
    desk = (DeskWithoutOrders if desk_hides_orders else InMemoryDesk)(job.tickets)
    model = PlayedModel(
        breaks_rules=breaks_rules,
        skips_skills=skips_skills,
        also_reads=tuple(map(str, also_reads)),
        pays=pays,
    )
    with Lab(model) as lab:
        # The defaults, whatever your shell or .env holds.
        agent = make_agent(desk, Settings.model_construct())
        report = await agent.run(job.request, lambda options: lab.seal(change(options)))
        if lab.api.crashes:
            raise lab.api.crashes[0]
        return Played(job, report, desk, tuple(lab.api.requests))


def without_the_skill_tool(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
    tools = options.tools if isinstance(options.tools, list) else []
    return dataclasses.replace(options, tools=[tool for tool in tools if tool != "Skill"])


def with_misspelled_names(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
    names = options.skills if isinstance(options.skills, list) else []
    return dataclasses.replace(options, skills=[name[:-1] for name in names])


def with_a_hook_that_refuses_skills(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
    async def refuse(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "no skills today",
            }
        }

    hooks = dict(options.hooks or {})
    hooks["PreToolUse"] = [
        *hooks.get("PreToolUse", []),
        HookMatcher(matcher="Skill", hooks=[refuse]),
    ]
    return dataclasses.replace(options, hooks=hooks)


Spoil = Callable[[Path], object]


def spoiled_copy(agent: Path, target: Path, skill: str, spoil: Spoil) -> Path:
    """A copy of the agent's folder in which something has happened to one SKILL.md."""
    shutil.copytree(agent, target, ignore=shutil.ignore_patterns("__pycache__"))
    spoil(target / "skills" / skill / "SKILL.md")
    return target


def rename_the_file(path: Path) -> None:
    """It happens when somebody tidies up. Claude Code looks for SKILL.md only."""
    path.rename(path.with_name("GUIDE.md"))


def start_with_an_empty_line(path: Path) -> None:
    """Now the first line isn't ``---``, so Claude Code can't read the description."""
    path.write_text("\n" + path.read_text(encoding="utf-8"), encoding="utf-8")


def set_other_limits(path: Path) -> None:
    """The shop changes its mind. The rules stay, and the two numbers don't."""
    limits = {"refund_limit_usd": 30, "refund_days": 10}
    path.with_name("limits.json").write_text(json.dumps(limits), encoding="utf-8")
