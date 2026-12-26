"""Runs the fixing agent and reports what really changed on disk."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.agent import AuditFailed
from dep_doctor.chat import ChatClient, chat
from dep_doctor.pins import read_pins
from dep_doctor.plan import UpgradePlan
from dep_doctor.prompts import fix_prompt

# ClaudeSDKClient itself fits this: called with options, it is an async context manager.
Connect = Callable[[ClaudeAgentOptions], AbstractAsyncContextManager[ChatClient]]


@dataclass(frozen=True)
class FixResult:
    """Measured from the file, never taken from what the agent says it did."""

    is_ok: bool
    headline: str
    changes: list[tuple[str, str, str]]  # name, old version, new version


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
    out: TextIO,
) -> FixResult:
    """Let the agent edit the pins, then report the difference."""
    target = project_dir / "pyproject.toml"
    original = target.read_text(encoding="utf-8")
    prompt = fix_prompt(plan.model_dump_json(include={"upgrades"}, indent=2))
    try:
        async with connect(options) as client:
            await chat(client, prompt, [], out)
    except AuditFailed as exc:
        changes = pin_changes(original, target.read_text(encoding="utf-8"))
        return FixResult(False, f"The run failed ({exc.subtype}). Changes left behind:", changes)
    changes = pin_changes(original, target.read_text(encoding="utf-8"))
    return FixResult(True, "Pins changed, not tested:" if changes else "No pins changed.", changes)
