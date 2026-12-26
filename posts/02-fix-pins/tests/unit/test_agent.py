from __future__ import annotations

import io
from pathlib import Path

import pytest

from dep_doctor.agent import AuditFailed, audit_once
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.options import build_options
from tests.fakes import (
    FAKE_KEY,
    FakeIndex,
    FakeRunner,
    init_message,
    make_settings,
    result_error,
    result_message,
    text_message,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def options():
    return build_options(make_settings(), Path("."), StaticKeyProvider(FAKE_KEY), FakeIndex())


async def test_streams_every_message_and_returns_result(options) -> None:
    runner = FakeRunner([init_message(), text_message("all good"), result_message()])
    out = io.StringIO()
    result = await audit_once(runner, options, "audit this", out)
    assert result.subtype == "success"
    assert out.getvalue().splitlines() == [
        "[init] model=claude-sonnet-5-5 tools=0 session=s-1",
        "all good",
        "[result] success turns=1 cost=$0.0123 session=s-1",
    ]
    assert runner.calls[0] == ("audit this", options)


async def test_error_result_then_result_error_becomes_audit_failed(options) -> None:
    runner = FakeRunner(
        [init_message(), result_message("error_max_budget_usd", is_error=True)],
        raise_after=result_error("error_max_budget_usd"),
    )
    with pytest.raises(AuditFailed) as info:
        await audit_once(runner, options, "audit this", io.StringIO())
    assert info.value.subtype == "error_max_budget_usd"
    assert info.value.errors == ["budget reached"]


async def test_error_result_without_exception(options) -> None:
    runner = FakeRunner([result_message("error_max_turns", is_error=True)])
    with pytest.raises(AuditFailed, match="error_max_turns"):
        await audit_once(runner, options, "audit this", io.StringIO())


async def test_no_result_is_a_failure(options) -> None:
    with pytest.raises(AuditFailed, match="no_result"):
        await audit_once(FakeRunner([init_message()]), options, "audit this", io.StringIO())
