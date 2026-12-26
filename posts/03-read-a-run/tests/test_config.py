from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from read_a_run.config import DEFAULT_MODEL, Settings


def test_defaults_are_limited_and_offline() -> None:
    settings = Settings(_env_file=None, ANTHROPIC_API_KEY=None)
    assert settings.model == DEFAULT_MODEL
    assert (settings.max_turns, settings.max_budget_usd) == (20, 0.50)
    assert settings.tests_use_live_api is False


def test_the_key_is_never_shown() -> None:
    settings = Settings(_env_file=None, ANTHROPIC_API_KEY="sk-ant-api03-FAKEFAKEFAKE")
    assert isinstance(settings.anthropic_api_key, SecretStr)
    assert "FAKEFAKEFAKE" not in repr(settings)


@pytest.mark.parametrize("limit", ["max_turns", "max_budget_usd"])
def test_a_zero_limit_is_rejected_before_it_reaches_the_sdk(limit: str) -> None:
    zero: dict[str, Any] = {limit: 0}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **zero)
