"""Reviews the order-emails example with the real model, once per kind of supervisor."""

from __future__ import annotations

import io
from pathlib import Path

import httpx2
import pytest

from dep_doctor.cli import SUPERVISORS, _parser, run_review
from dep_doctor.config import Settings
from dep_doctor.keys import SettingsKeyProvider
from dep_doctor.runner import SdkRunner
from dep_doctor.sources import WebSources

PROJECT = Path(__file__).parents[2] / "examples" / "order-emails"
pytestmark = [pytest.mark.live, pytest.mark.anyio]


@pytest.mark.parametrize("supervisor", SUPERVISORS)
async def test_the_team_finds_the_jinja2_trap(live_settings: Settings, supervisor: str) -> None:
    out = io.StringIO()
    async with httpx2.AsyncClient(timeout=20.0, follow_redirects=True) as http:
        code = await run_review(
            _parser().parse_args(["review", str(PROJECT), "--supervisor", supervisor]),
            live_settings,
            SettingsKeyProvider(live_settings),
            WebSources(http),
            SdkRunner(),
            out,
        )
    print(out.getvalue())  # shown with -s, or when an assertion below fails
    assert code == 0
    assert "jinja2     3.0.3" in out.getvalue()
    assert "from jinja2 import Environment, contextfilter" in out.getvalue()
    assert "FAKEFAKEFAKE" not in out.getvalue()
