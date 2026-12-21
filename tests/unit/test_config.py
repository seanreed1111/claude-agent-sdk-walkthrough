from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from dep_doctor.config import DEFAULT_MODEL, Settings
from tests.fakes import make_settings


def test_defaults_are_safe() -> None:
    settings = make_settings()
    assert settings.model == DEFAULT_MODEL
    assert settings.max_budget_usd == 0.50
    assert settings.anthropic_api_key is None
    assert settings.tests_use_live_api is False


def test_key_is_secret_and_never_shown() -> None:
    settings = make_settings(ANTHROPIC_API_KEY="sk-ant-api03-FAKEFAKEFAKE")
    assert isinstance(settings.anthropic_api_key, SecretStr)
    assert "FAKEFAKEFAKE" not in repr(settings)


def test_budget_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_budget_usd=0)


def test_dotenv_file_is_read(tmp_path) -> None:
    env_file = tmp_path / "local.env"
    env_file.write_text("DEP_DOCTOR_MAX_TURNS=3\nANTHROPIC_API_KEY=sk-ant-api03-FAKEFAKEFAKE\n")
    settings = Settings(_env_file=env_file)
    assert settings.max_turns == 3
    assert settings.anthropic_api_key is not None
