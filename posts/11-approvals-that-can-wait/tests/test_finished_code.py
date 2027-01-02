"""What the last version does on days that the lesson doesn't play."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Any

import anyio
import pytest
from claude_agent_sdk import (
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    create_sdk_mcp_server,
    query,
    tool,
)

from approvals_that_wait.agent import Office, shared_options
from approvals_that_wait.bank import Payment
from approvals_that_wait.book import SqliteBook
from approvals_that_wait.config import Settings
from approvals_that_wait.jobs import EASY, LAPTOP, MONDAY, text
from approvals_that_wait.lab import Lab
from approvals_that_wait.load import LAST_STEP, answer, load_approvals
from approvals_that_wait.played_model import PlayedModel


@tool("pay_invoice", "Pay one invoice.", {"invoice": str, "amount": float})
async def pay_invoice(_: dict[str, Any]) -> dict[str, Any]:
    raise AssertionError("nobody may pay here")


async def not_yet(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "defer"}}


async def _resume_after_the_call_is_lost() -> tuple[Sequence[Payment], str]:
    """Returns what was paid, and the state of the question."""
    code = load_approvals(answer(LAST_STEP))
    with Lab(PlayedModel()) as lab:
        bank, book = EASY.bank(), SqliteBook(lab.root / "book.sqlite")
        options = shared_options(Settings.model_construct())
        office = Office(bank, book, MONDAY, options, lab.query)
        await code.start(office, text([LAPTOP]))
        (question,) = book.unanswered()
        book.answer(question.call_id, yes=True, reason="", on=MONDAY)
        # The call is lost: a prompt came while it was still waiting.
        lost = replace(
            options,
            resume=question.session,
            permission_mode="dontAsk",
            mcp_servers={"bank": create_sdk_mcp_server("bank", tools=[pay_invoice])},
            hooks={"PreToolUse": [HookMatcher(hooks=[not_yet])]},
        )
        async for _ in lab.query(prompt="Any news?", options=lost):
            pass
        await code.resume(replace(office, today=MONDAY + timedelta(1)))
        found = book.find(question.call_id)
    assert found is not None
    return bank.payments, found.state


def test_a_call_that_does_not_wait_any_more_is_never_called_done(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without anyio's test runner, which takes a late complaint of the SDK's for a failure."""
    payments, state = anyio.run(_resume_after_the_call_is_lost)
    assert not payments
    assert state == "taken"
    assert "Nobody knows how this ended" in caplog.text


def test_the_office_takes_the_real_query() -> None:
    assert Office(EASY.bank(), None, MONDAY, shared_options(Settings.model_construct()), query)  # type: ignore[arg-type]
