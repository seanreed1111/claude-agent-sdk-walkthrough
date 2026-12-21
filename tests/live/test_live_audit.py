"""End-to-end audit of the sample project against the real API."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from dep_doctor.agent import audit_once
from dep_doctor.config import Settings
from dep_doctor.keys import SettingsKeyProvider
from dep_doctor.options import build_options
from dep_doctor.prompts import audit_prompt
from dep_doctor.runner import SdkRunner

SAMPLE = Path(__file__).parents[2] / "examples" / "sample-project"
pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_part1_audit_answers_from_pasted_pyproject(live_settings: Settings) -> None:
    options = build_options(live_settings, SettingsKeyProvider(live_settings))
    prompt = audit_prompt((SAMPLE / "pyproject.toml").read_text(encoding="utf-8"))
    out = io.StringIO()
    result = await audit_once(SdkRunner(), options, prompt, out)
    assert not result.is_error
    transcript = out.getvalue().lower()
    assert "requests" in transcript
    assert "[tool call]" not in transcript  # part 1 has no tools
