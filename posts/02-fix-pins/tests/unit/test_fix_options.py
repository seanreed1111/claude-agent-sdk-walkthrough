from __future__ import annotations

from pathlib import Path

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from dep_doctor.checks import CheckLog
from dep_doctor.fix_options import build_fix_options
from dep_doctor.gate import Gate
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.plan import UpgradePlan
from tests.fakes import FAKE_KEY, FakeChecks, make_settings

PROJECT = Path(__file__).parents[2] / "examples" / "order-emails"
EMPTY_PLAN = UpgradePlan(upgrades=[], skipped=[])


def options() -> ClaudeAgentOptions:
    checks, log = FakeChecks(), CheckLog()
    return build_fix_options(
        make_settings(fix_max_turns=7, fix_check_timeout_seconds=60),
        PROJECT,
        StaticKeyProvider(FAKE_KEY),
        EMPTY_PLAN,
        checks,
        log,
        Gate(PROJECT, checks, log),
    )


def test_edits_always_need_a_yes() -> None:
    built = options()
    assert built.tools == ["Read", "Glob", "Edit"]
    assert built.allowed_tools == []  # so the callback is asked about every edit
    assert built.permission_mode == "default"
    assert built.can_use_tool is not None


def test_the_policy_hook_sees_every_tool_and_fails_closed() -> None:
    [matcher] = (options().hooks or {})["PreToolUse"]
    assert matcher.matcher is None
    assert matcher.on_failure == "block"


def test_limits_and_isolation() -> None:
    built = options()
    assert (built.max_turns, built.max_budget_usd) == (7, 0.50)
    assert built.setting_sources == [] and built.strict_mcp_config is True
    assert built.env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert built.verbatim_prompts is True


@pytest.mark.anyio
async def test_the_callback_applies_the_policy_too() -> None:
    can_use_tool = options().can_use_tool
    assert can_use_tool is not None
    context = ToolPermissionContext(tool_use_id="t1")
    allowed = await can_use_tool("Read", {"file_path": "pyproject.toml"}, context)
    denied = await can_use_tool("Bash", {"command": "ls"}, context)
    assert isinstance(allowed, PermissionResultAllow)
    assert isinstance(denied, PermissionResultDeny)


def test_the_hooks_outlive_the_checks_they_run() -> None:
    hooks = options().hooks or {}
    [after_edit], [at_stop] = hooks["PostToolUse"], hooks["Stop"]
    assert after_edit.matcher == "Edit" and after_edit.on_failure == "block"
    assert after_edit.timeout is not None and after_edit.timeout > 60
    assert at_stop.timeout is not None and at_stop.timeout > 60


def test_no_structured_output_so_the_stop_hook_counts() -> None:
    assert options().output_format is None


def test_the_only_mcp_tool_reads_check_output() -> None:
    built = options()
    assert isinstance(built.mcp_servers, dict) and list(built.mcp_servers) == ["checks"]
