"""Settings are read from a file or the environment once, and have safe defaults."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from long_runs.base_options import base_options
from long_runs.config import Settings
from long_runs.drive import InMemoryDrive


def test_it_reads_a_dotenv_file_and_hides_the_key(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-ant-FAKEFAKEFAKE\nLONG_RUNS_MAX_TURNS=7\n")
    settings = Settings(_env_file=env)
    assert settings.max_turns == 7
    assert "FAKEFAKEFAKE" not in repr(settings)
    options = base_options(InMemoryDrive([]), settings)
    assert options.env["ANTHROPIC_API_KEY"] == "sk-ant-FAKEFAKEFAKE"


def test_live_tests_are_off_and_runs_have_limits() -> None:
    settings = Settings.model_construct()
    assert not settings.tests_use_live_api
    assert settings.max_turns > 0 and settings.max_budget_usd > 0


def test_a_limit_of_nothing_is_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_budget_usd=0)
