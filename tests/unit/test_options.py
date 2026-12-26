from __future__ import annotations

import json

from dep_doctor.keys import SettingsKeyProvider, StaticKeyProvider
from dep_doctor.options import build_options, describe_options
from tests.fakes import FAKE_KEY, make_settings


def test_part1_has_no_tools_and_ignores_user_config() -> None:
    options = build_options(make_settings(), SettingsKeyProvider(make_settings()))
    assert options.tools == []
    assert options.allowed_tools == []
    assert options.setting_sources == []
    assert options.strict_mcp_config is True


def test_prompts_are_sent_as_written() -> None:
    options = build_options(make_settings(), SettingsKeyProvider(make_settings()))
    assert options.verbatim_prompts is True


def test_limits_come_from_settings() -> None:
    settings = make_settings(model="claude-test-model", max_turns=4, max_budget_usd=0.1)
    options = build_options(settings, SettingsKeyProvider(settings))
    assert (options.model, options.max_turns, options.max_budget_usd) == (
        "claude-test-model",
        4,
        0.1,
    )


def test_key_reaches_cli_env_from_provider() -> None:
    options = build_options(make_settings(), StaticKeyProvider(FAKE_KEY))
    assert options.env["ANTHROPIC_API_KEY"] == FAKE_KEY.get_secret_value()


def test_no_key_leaves_the_cli_to_its_own_login() -> None:
    options = build_options(make_settings(), SettingsKeyProvider(make_settings()))
    assert "ANTHROPIC_API_KEY" not in options.env


def test_describe_never_prints_the_key() -> None:
    options = build_options(make_settings(), StaticKeyProvider(FAKE_KEY))
    text = json.dumps(describe_options(options))
    assert "FAKEFAKEFAKE" not in text
    assert '"api_key": "set"' in text
