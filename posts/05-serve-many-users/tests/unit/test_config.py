from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from dep_doctor.server import build
from tests.fakes import FAKE_KEY, make_settings


def test_defaults_are_absolute_and_careful() -> None:
    settings = make_settings()
    assert settings.workspaces_dir.is_absolute() and settings.database_path.is_absolute()
    assert settings.host == "127.0.0.1"
    assert settings.demo_tokens == {}
    assert not settings.tests_use_live_api


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"max_budget_usd": 2}, "at least one message"),
        ({"workspaces_dir": "w", "database_path": "w/x.db"}, "must not be inside"),
        ({"demo_tokens": {"alice": ""}}, "token of their own"),
        ({"demo_tokens": {"alice": "a", "bob": "a"}}, "token of their own"),
        ({"demo_tokens": {"../bob": "a"}}, "pattern"),
    ],
)
def test_settings_that_make_no_sense(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make_settings(**changes)


def test_the_server_refuses_to_start_half_configured(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        build(make_settings())
    with pytest.raises(SystemExit, match="DEMO_TOKENS"):
        build(make_settings(ANTHROPIC_API_KEY=FAKE_KEY))
