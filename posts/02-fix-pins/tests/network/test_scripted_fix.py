"""The whole of `dep-doctor fix` with nothing faked but the model.

The Claude Code CLI, uv, PyPI and the example's own tests are real. The script plays a
model that tries every ceiling, is sent back, reads the test output, and gives in on
jinja2. Run it with ``-s`` to watch.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.cli import _uv_checks
from dep_doctor.config import Settings
from tests.integration.conftest import FixHarness
from tests.scripted_api import call, say

pytestmark = [pytest.mark.network, pytest.mark.anyio]


async def test_the_example_is_fixed_as_far_as_its_code_allows(
    network_settings: Settings, harness: FixHarness, tmp_path: Path
) -> None:
    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("urllib3", "1.26.18", "2.8.1")],
            [harness.bump("requests", "2.31.0", "2.34.2")],
            [harness.bump("jinja2", "3.0.3", "3.1.6")],
            [say("All three pins are at their latest versions.")],
            [call("mcp__checks__last_output")],
            [harness.bump("jinja2", "3.1.6", "3.0.3")],
            [say("urllib3 and requests are at their latest versions. jinja2 stays at 3.0.3.")],
        ],
        _uv_checks(network_settings, tmp_path / "scratch"),
    )
    print(run.output)
    assert run.code == 0
    assert run.pyproject == harness.original.replace("1.26.18", "2.8.1").replace("2.31.0", "2.34.2")
    # The real pytest failure reached the model, as a tool result.
    assert "cannot import name 'contextfilter'" in str(run.api.requests[-1]["messages"])
