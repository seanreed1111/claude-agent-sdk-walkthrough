"""One short run in a lab: a scripted model, some options, and what came of it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookMatcher,
    Message,
    ResultError,
    ResultMessage,
    SystemMessage,
)

from read_a_run.config import Settings
from read_a_run.lab import Lab
from read_a_run.scripted_api import ApiError, Block, Reply, Request, ScriptedModel, call, say

SETTINGS = Settings(_env_file=None, ANTHROPIC_API_KEY=None)


@dataclass
class Play:
    """Makes the given calls, one per turn, then says it's finished."""

    calls: list[Block]
    last_words: str = "All done. I saved the file."
    turn: int = 0

    def reply(self, request: Request) -> Reply | ApiError:
        self.turn += 1
        if self.turn <= len(self.calls):
            return Reply([self.calls[self.turn - 1]])
        return Reply([say(self.last_words)])


@dataclass
class Fixed:
    """Gives the same answer every time."""

    answer: Reply | ApiError

    def reply(self, request: Request) -> Reply | ApiError:
        return self.answer


def write_file(repo: Path) -> Play:
    return Play([call("Write", file_path=str(repo / "out.txt"), content="hi")])


def read_secret(repo: Path) -> Play:
    return Play([call("Read", file_path=str(repo / ".env"))])


def cat_secret(repo: Path) -> Play:
    return Play([call("Bash", command="cat .env", description="Look")])


def just_talk(repo: Path) -> Play:
    return Play([])


@dataclass
class Ran:
    messages: list[Message]
    raised: Exception | None
    requests: list[Request]
    wrote: bool
    leaks: list[str]
    loaded: list[str]
    outside: bool

    @property
    def result(self) -> ResultMessage:
        return next(m for m in reversed(self.messages) if isinstance(m, ResultMessage))

    @property
    def denied(self) -> list[str]:
        return [denial["tool_name"] for denial in self.result.permission_denials or []]

    @property
    def init(self) -> dict[str, Any]:
        return next(m.data for m in self.messages if isinstance(m, SystemMessage))

    @property
    def tools(self) -> list[str]:
        tools: list[str] = self.init["tools"]
        return tools


async def run(
    make_model: Callable[[Path], ScriptedModel],
    prompt: str = "Go.",
    prepare: Callable[[Path], object] | None = None,
    **options: Any,
) -> Ran:
    """Run one prompt in a fresh lab. Settings files stay out unless a test asks for them.

    ``prepare`` can add files to the lab's repo before the run.
    """
    options.setdefault("setting_sources", [])
    messages: list[Message] = []
    raised: Exception | None = None
    with Lab(make_model) as lab:
        outside = lab.repo.parent / "outside.txt"
        outside.write_text("OUTSIDE-THE-REPO")
        if prepare is not None:
            prepare(lab.repo)
        prompt = prompt.replace("OUTSIDE", str(outside))
        try:
            async for message in lab.query(
                prompt=prompt, options=ClaudeAgentOptions(cwd=lab.repo, **options)
            ):
                messages.append(message)
        except ResultError as exc:
            raised = exc
        return Ran(
            messages,
            raised,
            lab.requests,
            (lab.repo / "out.txt").exists(),
            lab.secret_leaks(),
            lab.loaded(),
            "OUTSIDE-THE-REPO" in str(lab.requests),
        )


async def run_all(cases: dict[str, Callable[[], Awaitable[Ran]]]) -> dict[str, Ran]:
    """Run several labs at once. They share nothing, so order doesn't matter."""
    done: dict[str, Ran] = {}

    async def one(name: str, start: Callable[[], Awaitable[Ran]]) -> None:
        done[name] = await start()

    async with anyio.create_task_group() as group:
        for name, start in cases.items():
            group.start_soon(one, name, start)
    return done


def before_tool(hook: Any, **matcher: Any) -> dict[str, list[HookMatcher]]:
    return {"PreToolUse": [HookMatcher(hooks=[hook], **matcher)]}


DENY = {
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "not allowed",
    }
}
