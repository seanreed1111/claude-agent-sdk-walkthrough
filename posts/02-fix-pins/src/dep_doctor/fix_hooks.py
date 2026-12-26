"""Hooks that check the fixing agent's work.

What a hook can do depends on when it runs. ``PreToolUse`` (in ``permissions.py``) runs
before the edit, so it can prevent it. ``PostToolUse`` runs after, so it can only say
what is wrong. ``Stop`` runs when the agent says it is finished, so it can send it back
to work. None of them can make sure of the outcome: that is ``fixer.py``'s job.
"""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import HookContext, HookInput, HookJSONOutput, HookMatcher

from dep_doctor.checks import CheckLog, ProjectChecks
from dep_doctor.gate import Gate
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
        # A hook's text reaches the model as guidance (a system message, with the default
        # model), not as tool data. So it holds our own words only. The raw output may
        # quote strangers; it stays in the log.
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


def make_test_hook(gate: Gate, max_retries: int, timeout_seconds: float) -> HookMatcher:
    """When the agent wants to stop, run the tests and send it back if they fail."""
    retries = 0

    async def hold_until_tests_pass(
        input_data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        nonlocal retries
        if input_data["hook_event_name"] != "Stop":
            return {}
        result = await gate.check()  # never raises
        if result.ok or retries >= max_retries:
            return {}
        # Our own limit. The CLI's (8 in a row) starts over whenever the agent calls a
        # tool, so an agent that keeps editing would never reach it.
        retries += 1
        return {
            "decision": "block",
            "reason": (
                "The project's tests fail with these pins, so you are not finished "
                f"(retry {retries} of {max_retries}). Call {CHECKS_TOOL} for the test "
                "output, work out which upgrade broke them, and set that pin lower or "
                "back to its original version."
            ),
        }

    # No on_failure here: Stop hooks ignore it. And if the hook times out, the agent
    # stops as if the tests had passed, so the timeout is longer than the tests' own.
    return HookMatcher(hooks=[hold_until_tests_pass], timeout=timeout_seconds + GRACE_SECONDS)
