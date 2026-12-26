"""Hooks that check the fixing agent's work.

What a hook can do depends on when it runs. ``PreToolUse`` (in ``permissions.py``) runs
before the edit, so it can prevent it. ``PostToolUse`` runs after, so it can only say
what is wrong.
"""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import HookContext, HookInput, HookJSONOutput, HookMatcher

from dep_doctor.checks import CheckLog, ProjectChecks
from dep_doctor.tools import CHECKS_TOOL

GRACE_SECONDS = 30.0  # a hook must outlive the command it runs, or its answer is lost


def make_resolve_hook(
    project_dir: Path, checks: ProjectChecks, log: CheckLog, timeout_seconds: float
) -> HookMatcher:
    """After each edit, tell the agent at once if the pins no longer fit together."""

    async def check_pins_resolve(
        input_data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        if input_data["hook_event_name"] != "PostToolUse":
            return {}
        result = await checks.resolve(project_dir)
        log.output = result.output
        if result.ok:
            return {}
        # A hook's text reaches the model as an instruction-level message, so it holds
        # our own words only. The raw output may quote strangers; it stays in the log.
        return {
            "decision": "block",
            "reason": (
                "The edit was made, but the check that the pins can be installed together "
                f"failed. Call {CHECKS_TOOL} for the resolver's output. If it is about a pin "
                "you changed, edit that pin again. If not, carry on."
            ),
        }

    return HookMatcher(
        matcher="Edit",
        hooks=[check_pins_resolve],
        timeout=timeout_seconds + GRACE_SECONDS,
        on_failure="block",
    )
