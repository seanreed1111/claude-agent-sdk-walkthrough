"""Runs the fixing agent, then decides whether its changes stay.

The hooks guide the agent. They can't guarantee the outcome: a turn limit, a budget
limit, a crash or a hook timeout all end a run without the Stop hook's yes. So the
decision is made here, after the agent is done, by looking at the file.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, TextIO

import anyio
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKError,
    ResultError,
    ResultMessage,
    UserMessage,
)

from dep_doctor.chat import ChatClient
from dep_doctor.fix_policy import unplanned_change
from dep_doctor.gate import Gate
from dep_doctor.pins import read_pins
from dep_doctor.plan import UpgradePlan
from dep_doctor.prompts import fix_prompt
from dep_doctor.render import render_message

REWIND_TIMEOUT_SECONDS = 30


class FixClient(ChatClient, Protocol):
    """The three ``ClaudeSDKClient`` methods a fix needs."""

    async def rewind_files(self, user_message_id: str) -> None: ...


# ClaudeSDKClient itself fits this: called with options, it is an async context manager.
Connect = Callable[[ClaudeAgentOptions], AbstractAsyncContextManager[FixClient]]


@dataclass(frozen=True)
class FixResult:
    """Measured from the file, never taken from what the agent says it did."""

    is_ok: bool
    headline: str
    changes: list[tuple[str, str, str]] = field(default_factory=list)  # name, old, new
    behind: list[str] = field(default_factory=list)  # planned, but still below the ceiling


def pin_changes(before: str, after: str) -> list[tuple[str, str, str]]:
    old, new = read_pins(before), read_pins(after)
    return [
        (name, pin.version, new[name].version)
        for name, pin in old.items()
        if new[name].version != pin.version
    ]


async def fix(
    connect: Connect,
    options: ClaudeAgentOptions,
    project_dir: Path,
    plan: UpgradePlan,
    gate: Gate,
    out: TextIO,
) -> FixResult:
    """Let the agent edit the pins. Keep the result only if it proves itself."""
    target = project_dir / "pyproject.toml"
    original = target.read_bytes()
    print("\nRunning the project's tests before changing anything", file=out)
    baseline = await gate.check()
    if not baseline.ok:
        # The gate could never open, and no failure could be blamed on an upgrade.
        print(baseline.output, file=out)
        return FixResult(False, "Nothing changed: the tests must pass before an upgrade.")

    prompt = fix_prompt(plan.model_dump_json(include={"upgrades"}, indent=2))
    try:
        async with connect(options) as client:
            problem, checkpoint = await _run_agent(client, prompt, out)
            if problem is None:
                judged = target.read_bytes()
                problem = await _verdict(original, judged, plan, gate, out)
                if problem is None and target.read_bytes() != judged:
                    problem = "pyproject.toml changed while it was being checked"
            if problem is not None:
                await _rewind(client, checkpoint, out)
    except ClaudeSDKError as exc:
        problem = f"the connection to Claude Code failed: {exc}"
    except BaseException:  # Ctrl-C included: never leave a half-finished edit behind
        target.write_bytes(original)
        raise

    if problem is not None:
        if target.read_bytes() != original:  # the rewind didn't do it, so we do
            target.write_bytes(original)
            print("[rollback] restored pyproject.toml from the copy in memory", file=out)
        return FixResult(False, f"Rolled back: {problem}.")
    final = target.read_text(encoding="utf-8")
    changes = pin_changes(original.decode(), final)
    headline = "Fixed, and the tests pass:" if changes else "No pins changed."
    return FixResult(True, headline, changes, _still_behind(final, plan))


def _still_behind(text: str, plan: UpgradePlan) -> list[str]:
    pins = read_pins(text)
    return [
        f"{u.name} {pins[u.name].version} (latest is {u.ceiling})"
        for u in plan.upgrades
        if pins[u.name].version != u.ceiling
    ]


async def _run_agent(client: FixClient, prompt: str, out: TextIO) -> tuple[str | None, str | None]:
    """Run one turn. Return what went wrong, if anything, and the checkpoint id."""
    checkpoint: str | None = None
    result: ResultMessage | None = None
    try:
        await client.query(prompt)
        async for message in client.receive_response():
            render_message(message, out)
            if isinstance(message, UserMessage) and checkpoint is None:
                # The first user message is our own prompt, played back with its id: the
                # state before any edit. Don't keep the latest one instead. A Stop hook's
                # feedback also arrives as a user message, and has no checkpoint.
                checkpoint = message.uuid
            elif isinstance(message, ResultMessage):
                result = message
    except ResultError as exc:
        return f"the run ended with {exc.subtype}", checkpoint
    if result is None:
        return "the run ended without a result", checkpoint
    if result.is_error:
        return f"the run ended with {result.subtype}", checkpoint
    return None, checkpoint


async def _verdict(
    original: bytes, current: bytes, plan: UpgradePlan, gate: Gate, out: TextIO
) -> str | None:
    """Judge the file itself. ``None`` means the changes may stay."""
    if current == original:
        return None
    # Every edit passed this check on its own. This is the whole file against the plan.
    change = unplanned_change(original.decode(), current.decode(), plan)
    if change is not None:
        return change
    tested = await gate.check()
    if not tested.ok:
        print(f"\n{tested.output}", file=out)
        return "the project's tests don't pass with the new pins"
    return None


async def _rewind(client: FixClient, checkpoint: str | None, out: TextIO) -> None:
    """Ask Claude Code to undo the agent's edits. The caller checks that it worked."""
    if checkpoint is None:
        return
    try:
        with anyio.fail_after(REWIND_TIMEOUT_SECONDS):
            await client.rewind_files(checkpoint)
    except Exception as exc:  # the SDK raises a plain Exception here
        print(f"[rollback] rewind failed: {exc}", file=out)
    else:
        print("[rollback] rewound the agent's edits", file=out)
