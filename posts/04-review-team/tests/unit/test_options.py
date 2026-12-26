from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.cli import _parser
from dep_doctor.contracts import Upgrade
from dep_doctor.desk import Desk
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.runner import SdkRunner
from dep_doctor.subagents import build_subagent_options
from dep_doctor.team import ClaudeTeam, build_team_options
from tests.fakes import FAKE_KEY, FakeSources, make_settings

DESK = Desk(Path("."), [Upgrade(package="jinja2", pinned="3.0.3", target="3.1.6")])


def test_subagents_get_only_their_own_tools() -> None:
    options = build_subagent_options(
        make_settings(), StaticKeyProvider(FAKE_KEY), FakeSources(), DESK
    )
    assert options.agents is not None
    tools = {name: agent.tools for name, agent in options.agents.items()}
    assert tools == {
        "security": ["mcp__sources__advisories", "mcp__desk__file_security"],
        "changes": ["mcp__sources__changelog", "mcp__desk__file_changes"],
        "usage": ["Read", "Glob", "mcp__desk__file_usage"],
    }
    assert options.tools == ["Agent", "Read", "Glob"]  # the ceiling for the whole tree
    assert options.env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"
    assert options.env["CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS"] == "1"


def test_the_same_limits_reach_every_kind_of_run() -> None:
    settings = make_settings(max_tries=4, max_turns=9, max_budget_usd=0.5)
    key = StaticKeyProvider(FAKE_KEY)
    team = ClaudeTeam(settings, key, FakeSources(), SdkRunner())
    for options in (
        build_subagent_options(settings, key, FakeSources(), DESK),
        build_team_options(settings, key, DESK, team),
    ):
        assert options.env["MAX_STRUCTURED_OUTPUT_RETRIES"] == "4"
        assert options.max_turns == 9 and options.max_budget_usd == 0.5
        assert options.setting_sources == [] and options.verbatim_prompts is True


def test_defaults() -> None:
    settings = make_settings()
    assert (settings.max_tries, settings.max_turns, settings.specialist_max_turns) == (3, 12, 12)
    assert settings.max_budget_usd == 1.0


def test_the_command_line() -> None:
    args = _parser().parse_args(["review", "x"])
    assert args.supervisor == "subagents" and not args.dry_run
    with pytest.raises(SystemExit):
        _parser().parse_args(["review", "x", "--supervisor", "nobody"])
