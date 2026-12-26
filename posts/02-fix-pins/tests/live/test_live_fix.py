"""Fixes a copy of the order-emails example with the real model."""

from __future__ import annotations

import io
import shutil
from pathlib import Path

import httpx2
import pytest
from claude_agent_sdk import ClaudeSDKClient

from dep_doctor.cli import _parser, _uv_checks, run_fix
from dep_doctor.config import Settings
from dep_doctor.keys import SettingsKeyProvider
from dep_doctor.pins import read_pins
from dep_doctor.pypi import PyPIIndex

EXAMPLES = Path(__file__).parents[2] / "examples"
pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_fix_raises_what_it_can_and_the_tests_still_pass(
    live_settings: Settings, tmp_path: Path
) -> None:
    project = tmp_path / "order-emails"
    shutil.copytree(EXAMPLES / "order-emails", project)
    before = read_pins((project / "pyproject.toml").read_text())
    report = EXAMPLES / "order-emails-report.json"
    argv = ["fix", str(project), "--report", str(report), "--trust-project-code"]
    out = io.StringIO()
    async with httpx2.AsyncClient(timeout=10.0) as http:
        code = await run_fix(
            _parser().parse_args(argv),
            live_settings,
            SettingsKeyProvider(live_settings),
            PyPIIndex(http),
            _uv_checks(live_settings, tmp_path / "scratch"),
            ClaudeSDKClient,
            out,
        )
    print(out.getvalue())  # shown with -s, or when an assertion below fails
    after = read_pins((project / "pyproject.toml").read_text())
    assert code == 0 and "Fixed, and the tests pass:" in out.getvalue()
    assert after["urllib3"].version != before["urllib3"].version
    assert after["requests"].version != before["requests"].version
    assert after["jinja2"].version.startswith("3.0.")  # 3.1 breaks the project's code
    assert "FAKEFAKEFAKE" not in out.getvalue()
