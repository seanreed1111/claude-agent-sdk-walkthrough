from __future__ import annotations

import json
from pathlib import Path

from dep_doctor.keys import SettingsKeyProvider, StaticKeyProvider
from dep_doctor.options import build_options, describe_options
from tests.fakes import FAKE_KEY, FakeIndex, make_settings

PROJECT = Path(__file__).parents[2] / "examples" / "sample-project"


def test_ignores_user_config() -> None:
    options = build_options(
        make_settings(), PROJECT, SettingsKeyProvider(make_settings()), FakeIndex()
    )
    assert options.setting_sources == []
    assert options.strict_mcp_config is True


def test_part2_read_and_glob_behind_a_permission_gate() -> None:
    options = build_options(
        make_settings(), PROJECT, SettingsKeyProvider(make_settings()), FakeIndex()
    )
    assert options.cwd == PROJECT
    assert options.tools == ["Read", "Glob"]
    # No allow entry for Read/Glob, or can_use_tool would never be asked.
    assert "Read" not in options.allowed_tools and "Glob" not in options.allowed_tools
    assert options.permission_mode == "default"
    hooks = options.hooks or {}
    assert [m.matcher for m in hooks["PreToolUse"]] == ["Read|Glob"]
    assert hooks["PreToolUse"][0].on_failure == "block"
    assert options.can_use_tool is not None


def test_prompts_are_sent_as_written() -> None:
    options = build_options(
        make_settings(), PROJECT, SettingsKeyProvider(make_settings()), FakeIndex()
    )
    assert options.verbatim_prompts is True


def test_limits_come_from_settings() -> None:
    settings = make_settings(model="claude-test-model", max_turns=4, max_budget_usd=0.1)
    options = build_options(settings, PROJECT, SettingsKeyProvider(settings), FakeIndex())
    assert (options.model, options.max_turns, options.max_budget_usd) == (
        "claude-test-model",
        4,
        0.1,
    )


def test_key_reaches_cli_env_from_provider() -> None:
    options = build_options(make_settings(), PROJECT, StaticKeyProvider(FAKE_KEY), FakeIndex())
    assert options.env["ANTHROPIC_API_KEY"] == FAKE_KEY.get_secret_value()


def test_no_key_leaves_the_cli_to_its_own_login() -> None:
    options = build_options(
        make_settings(), PROJECT, SettingsKeyProvider(make_settings()), FakeIndex()
    )
    assert "ANTHROPIC_API_KEY" not in options.env


def test_describe_never_prints_the_key() -> None:
    options = build_options(make_settings(), PROJECT, StaticKeyProvider(FAKE_KEY), FakeIndex())
    text = json.dumps(describe_options(options))
    assert "FAKEFAKEFAKE" not in text
    assert '"api_key": "set"' in text


def test_part3_custom_tool_on_an_in_process_server() -> None:
    options = build_options(make_settings(), PROJECT, StaticKeyProvider(FAKE_KEY), FakeIndex())
    assert isinstance(options.mcp_servers, dict)
    servers = options.mcp_servers
    assert list(servers) == ["deps"]
    assert servers["deps"]["type"] == "sdk"
    assert options.allowed_tools == ["mcp__deps__pypi_latest_version"]
    assert describe_options(options)["mcp_servers"] == {"deps": "sdk"}
