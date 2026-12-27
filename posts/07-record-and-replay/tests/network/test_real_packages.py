"""A good run with nothing faked but the model: uv, PyPI and the example's tests are real."""

from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.cli import uv_checks
from dep_doctor.config import Settings
from tests import scripts
from tests.fakes import FakePerson, ScriptedModels
from tests.harness import FixHarness

pytestmark = [pytest.mark.network, pytest.mark.anyio]


async def test_the_scripted_upgrade_works_with_the_real_packages(
    network_settings: Settings, tmp_path: Path
) -> None:
    models = ScriptedModels(scripts.GOOD_AGENT, scripts.GOOD_REVIEWER)
    run = await FixHarness(tmp_path).run(
        models,
        person=FakePerson(True),
        checks=uv_checks(network_settings, tmp_path / "real"),
    )
    print(run.output)
    assert run.code == 0
    # The failure that FakeChecks plays is the one the real packages give.
    assert "cannot import name 'contextfilter' from 'jinja2'" in models.seen("agent")
