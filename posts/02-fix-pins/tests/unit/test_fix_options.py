from __future__ import annotations

from pathlib import Path

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from dep_doctor.fix_options import build_fix_options
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.plan import UpgradePlan
from tests.fakes import FAKE_KEY, make_settings

PROJECT = Path(__file__).parents[2] / "examples" / "order-emails"
EMPTY_PLAN = UpgradePlan(upgrades=[], skipped=[])


def options() -> ClaudeAgentOptions:
    return build_fix_options(
        make_settings(fix_max_turns=7), PROJECT, StaticKeyProvider(FAKE_KEY), EMPTY_PLAN
    )


def test_edits_always_need_a_yes() -> None:
    built = options()
    assert built.tools == ["Read", "Glob", "Edit"]
    assert "Edit" not in built.allowed_tools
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


@pytest.mark.anyio
async def test_the_callback_applies_the_policy_too() -> None:
    can_use_tool = options().can_use_tool
    assert can_use_tool is not None
    context = ToolPermissionContext(tool_use_id="t1")
    allowed = await can_use_tool("Read", {"file_path": "pyproject.toml"}, context)
    denied = await can_use_tool("Bash", {"command": "ls"}, context)
    assert isinstance(allowed, PermissionResultAllow)
    assert isinstance(denied, PermissionResultDeny)
