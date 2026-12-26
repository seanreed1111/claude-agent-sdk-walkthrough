from __future__ import annotations

import json
import sys
from pathlib import Path

from dep_doctor.keys import SettingsKeyProvider, StaticKeyProvider
from dep_doctor.models import AuditReport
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
    assert servers["deps"]["type"] == "sdk"
    assert "mcp__deps__pypi_latest_version" in options.allowed_tools


def test_part4_external_osv_server_over_stdio_by_default() -> None:
    options = build_options(make_settings(), PROJECT, StaticKeyProvider(FAKE_KEY), FakeIndex())
    assert isinstance(options.mcp_servers, dict)
    osv = options.mcp_servers["osv"]
    assert osv == {"type": "stdio", "command": sys.executable, "args": ["-m", "osv_mcp"]}
    assert options.allowed_tools == [
        "mcp__deps__pypi_latest_version",
        "mcp__osv__query_vulnerabilities",
    ]
    assert describe_options(options)["mcp_servers"] == {"deps": "sdk", "osv": "stdio"}


def test_part4_osv_over_http_when_the_flag_is_on() -> None:
    settings = make_settings(osv_uses_http=True, osv_http_url="http://127.0.0.1:9999/mcp")
    options = build_options(settings, PROJECT, StaticKeyProvider(FAKE_KEY), FakeIndex())
    assert isinstance(options.mcp_servers, dict)
    assert options.mcp_servers["osv"] == {"type": "http", "url": "http://127.0.0.1:9999/mcp"}


def test_part5_final_answer_uses_the_report_schema() -> None:
    options = build_options(make_settings(), PROJECT, StaticKeyProvider(FAKE_KEY), FakeIndex())
    assert options.output_format == {
        "type": "json_schema",
        "schema": AuditReport.model_json_schema(),
    }
    assert describe_options(options)["output_format"] == "json_schema"
