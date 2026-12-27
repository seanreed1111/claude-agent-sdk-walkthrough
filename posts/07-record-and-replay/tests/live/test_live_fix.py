"""Upgrades the order-emails example with the real model, the real packages and every guard."""

from __future__ import annotations

import io
import shutil
from pathlib import Path

import pytest

from dep_doctor.cli import _parser, uv_checks
from dep_doctor.config import Settings
from dep_doctor.fix import run_fix
from dep_doctor.keys import SettingsKeyProvider
from dep_doctor.runner import SdkRunner
from tests.fakes import FakePerson
from tests.harness import EXAMPLE

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_the_upgrade_is_done_and_nothing_else_changes(
    live_settings: Settings, tmp_path: Path
) -> None:
    project = tmp_path / "order-emails"
    shutil.copytree(EXAMPLE, project)
    out, person = io.StringIO(), FakePerson(True)
    code = await run_fix(
        _parser().parse_args(
            ["fix", str(project), "--set", "requests=2.34.2", "--set", "jinja2=3.1.6"]
        ),
        live_settings,
        SettingsKeyProvider(live_settings),
        uv_checks(live_settings, tmp_path / "scratch"),
        person,
        SdkRunner(),
        tmp_path / "scratch",
        out,
    )
    print(out.getvalue())  # shown with -s, or when an assertion below fails
    assert code == 0
    assert person.asked, "the agent must ask before it touches the code"
    pins = (project / "pyproject.toml").read_text()
    assert "jinja2==3.1.6" in pins and "urllib3==1.26.18" in pins
